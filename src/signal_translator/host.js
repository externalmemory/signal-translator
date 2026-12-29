// Runs inside Signal's page. It collects new messages from accepted chats, and replies in the same chat.
() => {
  if (globalThis.signalTranslator) return 'OK';
  const chats = window.ConversationController;
  const kind = Object.getPrototypeOf(chats.getAll()[0]);
  for (const method of ['onNewMessage', 'enqueueMessageForSend', 'getAccepted', 'isBlocked']) {
    if (typeof kind[method] !== 'function') return `this version of Signal has no ${method}`;
  }
  // By itself, Signal counts a chat without messages as accepted: a stranger's first message would pass.
  const open = (chat) =>
    chat.getAccepted({ ignoreEmptyConvo: true }) && !chat.isBlocked() && !chat.get('left') &&
    !chat.get('terminated') && !(chat.get('announcementsOnly') && !chat.areWeAdmin());
  const waiting = [];
  const original = kind.onNewMessage;
  kind.onNewMessage = function (message, ...rest) {
    try {
      const { id, type, body, isViewOnce, sourceServiceId, storyId } = message.attributes;
      if (type === 'incoming' && body && !isViewOnce && !storyId && sourceServiceId && open(this)) {
        waiting.push({ id, body, chat: this.id, at: Date.now() });
        if (waiting.length > 200) waiting.shift();
      }
    } catch {}
    return original.call(this, message, ...rest);
  };
  globalThis.signalTranslator = {
    // New messages with their age in seconds, and whether a call is in progress.
    look: () => ({
      messages: waiting.splice(0).map(({ at, ...message }) => ({ ...message, age: (Date.now() - at) / 1000 })),
      call: window.reduxStore.getState().calling.activeCallState !== undefined,
    }),
    reply: async (id, body) => {
      const message = window.MessageCache.getById(id);
      if (!message || message.get('deletedForEveryone')) return 'the message is gone';
      const { type, sent_at, sourceServiceId, body: text, bodyRanges, conversationId } = message.attributes;
      const chat = chats.get(conversationId);
      if (type !== 'incoming' || !chat || !open(chat)) return 'the chat is closed';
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
