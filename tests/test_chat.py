import json
import subprocess

import pytest

from signal_translator import chat


@pytest.mark.parametrize("text, target", [
    ("Увидимся завтра в 10?", "en"), ("See you at 10", "ru"), ("ok", "ru"), ("Да", "en"),
    ("Смотри https://example.com/some/long/path", "en"),
    ("👍", None), ("https://example.com/page", None), ("12:30", None), ("Побачимось о п'ятій, її дім", None),
    ("a" * 2000, None),
])
def test_which_messages_are_translated(text, target):
    assert chat.wanted(text) == target


def test_a_reply_is_sent_without_logging_the_text():
    sent = []
    said = chat.handle({"id": "1", "body": "Секретное слово"}, lambda text, target: ("A secret word", 0, 0),
                       lambda *reply: sent.append(reply) or "sent", chat.Limit())
    assert sent == [("1", "A secret word")]
    assert said.endswith("sent") and "secret" not in said.lower() and "Секрет" not in said


def test_replies_are_limited():
    now = [0]
    limit = chat.Limit(lambda: now[0])
    assert [limit.allows() for _ in range(chat.MOST + 1)] == [True] * chat.MOST + [False]
    now[0] = 61
    assert limit.allows()


JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
FAKE = """
const sent = [], kept = {};
const make = (id, title, accepted = true) => ({ id, getTitle: () => title, getAccepted: () => accepted,
  seen: 0, onNewMessage(m) { this.seen += 1; return 'kept'; },
  enqueueMessageForSend: async (message, options) => { sent.push([id, message, options]); } });
const chats = [make('a', 'Test'), make('b', 'Other'), make('c', 'Twice'), make('d', 'Twice'), make('e', 'New', false)];
let call;
globalThis.window = { ConversationController: { getAll: () => chats },
  reduxStore: { getState: () => ({ calling: { activeCallState: call } }) },
  MessageCache: { getById: (id) => kept[id] } };
const message = (chat, id, more) => { const attributes = { id, type: 'incoming', body: 'hi', sent_at: 5,
    sourceServiceId: 'who', conversationId: chat.id, ...more };
  kept[id] = { attributes, get: (key) => attributes[key] }; return chat.onNewMessage(kept[id]); };
const install = INSTALL;
(async () => {
  const out = { twice: install('Twice'), none: install('Nobody'), fresh: install('New'), ok: install('Test') };
  out.returned = message(chats[0], '1');
  message(chats[0], '2', { type: 'outgoing' }); message(chats[0], '3', { isViewOnce: true });
  message(chats[0], '4', { body: undefined }); message(chats[1], '5');
  out.seen = chats[0].seen;
  out.first = signalTranslator.look(); call = {}; out.second = signalTranslator.look();
  out.reply = await signalTranslator.reply('1', 'привет');
  out.elsewhere = await signalTranslator.reply('5', 'x');
  kept['1'].attributes.deletedForEveryone = true; out.deleted = await signalTranslator.reply('1', 'x');
  out.sent = sent; print(JSON.stringify(out));
})();
"""


@pytest.mark.skipif(not chat.Path(JSC).exists(), reason="needs macOS")
def test_only_the_named_chat_is_read_and_answered():
    script = FAKE.replace("INSTALL", chat.Path(chat.__file__).with_name("chat.js").read_text())
    out = json.loads(subprocess.run([JSC, "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["twice"].startswith("FAIL: 2") and out["none"].startswith("FAIL: 0") and "accepted" in out["fresh"]
    assert out["ok"] == "OK" and out["returned"] == "kept" and out["seen"] == 4
    assert out["first"] == {"messages": [{"id": "1", "body": "hi"}], "call": False}
    assert out["second"] == {"messages": [], "call": True}
    assert (out["reply"], out["elsewhere"], out["deleted"]) == ("sent", "wrong chat", "gone")
    [(where, message, options)] = out["sent"]
    assert where == "a" and message["body"] == "привет" and options == {"dontClearDraft": True}
    assert message["quote"]["id"] == 5 and message["quote"]["authorAci"] == "who"
