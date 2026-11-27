import type { SavedMessage } from './types';

/** Rejected requests were never persisted: remove only that optimistic pair. */
export function discardRejectedTurn(messages: SavedMessage[], userId: number, assistantId: number): SavedMessage[] {
  return messages.filter(message => message.id !== userId && message.id !== assistantId);
}
