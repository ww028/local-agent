"""HTTP surface for the Aim 2 rule studio experiment."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.rule_studio_service import RuleStudioError, RuleStudioService


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class SourceInput(Strict):
    source: str = Field(min_length=1, max_length=4000)


class RevisionInput(Strict):
    base_revision: int = Field(ge=1, le=999)
    draft: dict[str, Any]
    note: str | None = Field(default=None, max_length=500)


class ConfirmInput(Strict):
    revision: int = Field(ge=1, le=999)
    draft_sha: str = Field(pattern=r'^[0-9a-f]{64}$')


class ExecuteInput(Strict):
    version: int = Field(ge=1, le=999)
    material: str = Field(min_length=1, max_length=4000)
    applicant: str


def make_router(get_service: Callable[[], RuleStudioService]) -> APIRouter:
    router = APIRouter(prefix='/api/rule-studio')

    def fail(exc: RuleStudioError) -> JSONResponse:
        body = {'code': exc.code, 'message': exc.message}
        if exc.detail is not None:
            body['detail'] = exc.detail
        return JSONResponse(body, status_code=exc.status, headers={'Cache-Control': 'no-store'})

    @router.post('/sessions', status_code=201)
    async def create(data: SourceInput):
        try:
            return await get_service().create(data.source)
        except RuleStudioError as exc:
            return fail(exc)

    @router.get('/sessions')
    def list_sessions():
        return {'sessions': get_service().repo.sessions()}

    @router.get('/sessions/{key}')
    def read(key: str):
        try:
            return get_service().view(key)
        except RuleStudioError as exc:
            return fail(exc)

    @router.post('/sessions/{key}/reextract')
    async def reextract(key: str):
        try:
            return await get_service().reextract(key)
        except RuleStudioError as exc:
            return fail(exc)

    @router.post('/sessions/{key}/source')
    async def change_source(key: str, data: SourceInput):
        try:
            return await get_service().change_source(key, data.source)
        except RuleStudioError as exc:
            return fail(exc)

    @router.post('/sessions/{key}/revisions', status_code=201)
    def revise(key: str, data: RevisionInput):
        try:
            return get_service().revise(key, data.base_revision, data.draft, data.note)
        except RuleStudioError as exc:
            return fail(exc)

    @router.post('/sessions/{key}/confirm')
    def confirm(key: str, data: ConfirmInput):
        try:
            return get_service().confirm(key, data.revision, data.draft_sha)
        except RuleStudioError as exc:
            return fail(exc)

    @router.post('/sessions/{key}/execute')
    async def execute(key: str, data: ExecuteInput):
        try:
            return await get_service().execute(key, data.version, data.material, data.applicant)
        except RuleStudioError as exc:
            return fail(exc)

    return router
