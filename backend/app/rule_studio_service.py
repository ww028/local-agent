"""Aim 2 rule studio orchestration: extract, revise, confirm, execute, re-extract.

Single local worker; mutations are serialized with one lock. Extraction never
auto-repairs, confirmation is explicit and immutable, execution never guesses.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from app.rule_contract import ContractError, check
from app.rule_studio import (
    MODEL,
    compile_draft,
    diff_drafts,
    draft_digest,
    evaluate,
    extract_draft,
    read_presence,
    source_digest,
)
from app.store.rule_studio import RuleStudioRepository


class RuleStudioError(Exception):
    def __init__(self, status: int, code: str, message: str, detail=None):
        self.status, self.code, self.message, self.detail = status, code, message, detail


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_text(value, name: str, limit: int = 4000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RuleStudioError(422, 'invalid_input', f'{name}不能为空')
    if len(value) > limit:
        raise RuleStudioError(422, 'invalid_input', f'{name}超过 {limit} 字符')
    return value


class RuleStudioService:
    def __init__(self, repo: RuleStudioRepository, extractor=extract_draft,
                 presence_reader=read_presence, model: str = MODEL):
        self.repo = repo
        self.extractor = extractor
        self.presence_reader = presence_reader
        self.model = model
        self.lock = asyncio.Lock()
        self.recovered = repo.recover()

    def view(self, key: str) -> dict:
        session = self.repo.session(key)
        if session is None:
            raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
        revisions = session['revisions']
        versions = session['versions']
        latest = revisions[-1] if revisions else None
        confirmed_version = versions[-1] if versions else None
        base = None
        if latest and latest.get('base_revision'):
            base = next((r for r in revisions if r['revision'] == latest['base_revision']), None)
        elif confirmed_version:
            base = next((r for r in revisions if r['revision'] == confirmed_version['revision']), None)
        session['latest_revision'] = latest['revision'] if latest else None
        session['latest_draft_sha'] = draft_digest(latest['draft']) if latest and latest['draft'] else None
        session['confirmed_version'] = confirmed_version['version'] if confirmed_version else None
        session['needs_confirmation'] = bool(latest and latest['ok'] and
                                             (not confirmed_version or confirmed_version['revision'] != latest['revision']))
        session['diff'] = diff_drafts(base['draft'] if base else None, latest['draft']) if latest and latest['draft'] else None
        return session

    async def create(self, source: str) -> dict:
        _require_text(source, '需求原文')
        key = str(uuid4())
        self.repo.create_session(key, source, source_digest(source), self.model)
        await self._extract_into(key, source, revision=1, base_revision=None)
        return self.view(key)

    async def reextract(self, key: str) -> dict:
        async with self.lock:
            session = self.repo.session(key)
            if session is None:
                raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
            revision = (session['revisions'][-1]['revision'] if session['revisions'] else 0) + 1
            self.repo.set_status(key, 'extracting')
            await self._extract_into(key, session['source'], revision=revision,
                                     base_revision=revision - 1, kind='model')
            return self.view(key)

    async def change_source(self, key: str, source: str) -> dict:
        _require_text(source, '需求原文')
        async with self.lock:
            session = self.repo.session(key)
            if session is None:
                raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
            if source == session['source']:
                raise RuleStudioError(409, 'unchanged', '需求原文没有变化，不需要重新提取')
            revision = (session['revisions'][-1]['revision'] if session['revisions'] else 0) + 1
            self.repo.touch_source(key, source, source_digest(source))
            self.repo.set_status(key, 'extracting')
            await self._extract_into(key, source, revision=revision,
                                     base_revision=revision - 1, kind='source_change')
            return self.view(key)

    async def _extract_into(self, key: str, source: str, *, revision: int,
                            base_revision: int | None, kind: str = 'model') -> None:
        try:
            outcome = await self.extractor(source)
        except asyncio.CancelledError:
            self.repo.set_status(key, 'failed', 'interrupted')
            raise
        except (asyncio.TimeoutError, TimeoutError):
            self.repo.set_status(key, 'failed', 'timeout')
            raise RuleStudioError(504, 'timeout', '本地模型超时，未生成草稿，可重试')
        except Exception as exc:  # httpx/HTTP/model errors must stay user-safe
            self.repo.set_status(key, 'failed', 'model_error')
            raise RuleStudioError(502, 'model_error', '本地模型调用失败，未生成草稿') from exc
        extraction = {'model': outcome.get('model'), 'prompt_version': outcome.get('prompt_version'),
                      'elapsed_ms': outcome.get('elapsed_ms'), 'error': outcome.get('error'),
                      'normalization': outcome.get('normalization'),
                      'raw': outcome.get('raw', '')[:20000]}
        if outcome.get('ok'):
            self.repo.add_revision(key, revision, kind, outcome['draft'], outcome['contract'],
                                   extraction, base_revision, None, True)
            self.repo.set_status(key, 'draft')
            return
        self.repo.add_revision(key, revision, kind, outcome.get('draft'), outcome.get('contract') or extraction,
                               extraction, base_revision, None, False)
        self.repo.set_status(key, 'failed', outcome.get('error') or 'invalid_output')

    def revise(self, key: str, base_revision: int, draft: dict, note: str | None) -> dict:
        session = self.repo.session(key)
        if session is None:
            raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
        if not session['revisions']:
            raise RuleStudioError(409, 'no_revision', '没有可修订的草稿')
        if base_revision != session['revisions'][-1]['revision']:
            raise RuleStudioError(409, 'stale_revision', '草稿已被更新，请基于最新修订再保存')
        try:
            check(session['source'], draft)
        except ContractError as exc:
            raise RuleStudioError(422, 'invalid_draft', '修订未通过结构校验', exc.as_dict()) from exc
        revision = base_revision + 1
        self.repo.add_revision(key, revision, 'human', draft, {'contract_valid': True},
                               {'note': note or '', 'model': None}, base_revision, note, True)
        self.repo.set_status(key, 'draft')
        return self.view(key)

    def confirm(self, key: str, revision: int, draft_sha: str) -> dict:
        session = self.repo.session(key)
        if session is None:
            raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
        revisions = session['revisions']
        if not revisions:
            raise RuleStudioError(409, 'no_revision', '没有可确认的草稿')
        latest = revisions[-1]
        if revision != latest['revision']:
            raise RuleStudioError(409, 'stale_revision', '只能确认最新修订')
        if not latest['ok'] or latest['draft'] is None:
            raise RuleStudioError(409, 'invalid_draft', '这条修订没有通过结构校验，不能确认')
        if draft_digest(latest['draft']) != draft_sha:
            raise RuleStudioError(409, 'digest_mismatch', '草稿内容已变化，请重新核对')
        existing = session['versions']
        if existing and existing[-1]['revision'] == revision:
            return self.view(key)
        version = (existing[-1]['version'] if existing else 0) + 1
        self.repo.add_version(key, version, revision, latest['draft'],
                              compile_draft(latest['draft']), draft_sha, session['source'])
        self.repo.set_status(key, 'confirmed')
        return self.view(key)

    async def execute(self, key: str, version: int, material: str, applicant: str) -> dict:
        _require_text(material, '材料正文')
        if applicant not in ('student', 'staff'):
            raise RuleStudioError(422, 'invalid_input', '未知报名人类型')
        session = self.repo.session(key)
        if session is None:
            raise RuleStudioError(404, 'not_found', '没有找到这次规则任务')
        target = next((v for v in session['versions'] if v['version'] == version), None)
        if target is None:
            raise RuleStudioError(409, 'no_version', '该版本不存在，请先确认草稿')
        execution_id = str(uuid4())
        try:
            presence = await self.presence_reader(material)
        except Exception as exc:
            self.repo.add_execution(execution_id, key, version, applicant, material, None, None,
                                    'failed', 'presence_failed', self.model)
            raise RuleStudioError(502, 'presence_failed', '本地模型未能读取材料，本次未执行') from exc
        result = evaluate(target['compiled'], presence, applicant)
        self.repo.add_execution(execution_id, key, version, applicant, material, presence, result,
                                'succeeded', None, self.model)
        return {'execution_id': execution_id, 'session_id': key, 'version': version,
                'applicant': applicant, 'material': material, 'presence': presence,
                'result': result, 'status': 'succeeded', 'created_at': _now()}
