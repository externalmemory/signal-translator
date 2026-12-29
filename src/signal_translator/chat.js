// Runs inside Signal's page. It touches one chat, and only through these three functions.
(name) => {
  const found = window.ConversationController.getAll().filter((c) => c.getTitle() === name);
  if (found.length !== 1) return `FAIL: ${found.length} chats have that name`;
  const chat = found[0];
  if (!chat.getAccepted()) return 'FAIL: that chat has not been accepted in Signal';
  for (const method of ['onNewMessage', 'enqueueMessageForSend']) {
    if (typeof chat[method] !== 'function') return `FAIL: this version of Signal has no ${method}`;
  }
  const waiting = [];
  const original = chat.onNewMessage;
  chat.onNewMessage = function (message, ...rest) {
    try {
      const { id, type, body, isViewOnce, sourceServiceId } = message.attributes;
      if (type === 'incoming' && body && !isViewOnce && sourceServiceId) waiting.push({ id, body });
    } catch {}
    return original.call(this, message, ...rest);
  };
  globalThis.signalTranslator = {
    // New messages, and whether a call is in progress: its sentences are translated first.
    look: () => ({
      messages: waiting.splice(0),
      call: window.reduxStore.getState().calling.activeCallState !== undefined,
    }),
    reply: async (id, body) => {
      const message = window.MessageCache.getById(id);
      if (!message || message.get('deletedForEveryone')) return 'gone';
      const { sent_at, sourceServiceId, body: text, bodyRanges, conversationId } = message.attributes;
      if (conversationId !== chat.id) return 'wrong chat';
      await chat.enqueueMessageForSend(
        {
          attachments: [],
          body,
          quote: {
            id: sent_at, authorAci: sourceServiceId, text, bodyRanges, messageId: id,
            attachments: [], isViewOnce: false, isGiftBadge: false, referencedMessageNotFound: false,
          },
        },
        { dontClearDraft: true }
      );
      return 'sent';
    },
  };
  return 'OK';
}
