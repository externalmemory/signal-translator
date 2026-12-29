import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from signal_translator import chat, host

JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
FAKE = """
const sent = [], kept = {};
class Conversation {
  constructor(id, more) { Object.assign(this, { id, accepted: true, blocked: false, seen: 0, data: {} }, more); }
  get(key) { return this.data[key]; }
  getAccepted({ ignoreEmptyConvo } = {}) { return this.accepted || (!ignoreEmptyConvo && this.empty); }
  isBlocked() { return this.blocked; }
  areWeAdmin() { return false; }
  onNewMessage(message) { this.seen += 1; return 'kept'; }
  async enqueueMessageForSend(message, options) { sent.push([this.id, message, options]); }
}
const chats = { a: new Conversation('a'), group: new Conversation('group'),
  stranger: new Conversation('stranger', { accepted: false, empty: true }), blocked: new Conversation('blocked', { blocked: true }),
  left: new Conversation('left', { data: { left: true } }), news: new Conversation('news', { data: { announcementsOnly: true } }) };
let call;
globalThis.window = { ConversationController: { getAll: () => Object.values(chats), get: (id) => chats[id] },
  reduxStore: { getState: () => ({ calling: { activeCallState: call } }) },
  MessageCache: { getById: (id) => kept[id] } };
const arrive = (chat, id, more) => {
  const attributes = { id, type: 'incoming', body: 'hi', sent_at: 5, sourceServiceId: 'who', conversationId: chat, ...more };
  kept[id] = { attributes, get: (key) => attributes[key] };
  return chats[chat].onNewMessage(kept[id]);
};
const install = INSTALL;
(async () => {
  const out = { ok: [install(), install()], returned: arrive('a', '1') };
  arrive('group', '2');
  for (const chat of ['stranger', 'blocked', 'left', 'news']) arrive(chat, 'no ' + chat);
  arrive('a', 'mine', { type: 'outgoing' }); arrive('a', 'once', { isViewOnce: true });
  arrive('a', 'story', { storyId: 's' }); arrive('a', 'picture', { body: undefined });
  out.seen = chats.a.seen; out.first = signalTranslator.look(); call = {}; out.second = signalTranslator.look();
  out.replies = [await signalTranslator.reply('1', 'привет'), await signalTranslator.reply('2', 'x'),
    await signalTranslator.reply('no stranger', 'x'), await signalTranslator.reply('mine', 'x')];
  kept['1'].attributes.deletedForEveryone = true; out.replies.push(await signalTranslator.reply('1', 'x'));
  out.sent = sent; print(JSON.stringify(out));
})();
"""


@pytest.mark.skipif(not Path(JSC).exists(), reason="needs macOS")
def test_only_accepted_chats_are_read_and_answered():
    script = FAKE.replace("INSTALL", host.SCRIPT.read_text())
    out = json.loads(subprocess.run([JSC, "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["ok"] == ["OK", "OK"] and out["returned"] == "kept" and out["seen"] == 5
    assert [(m["id"], m["chat"], m["body"]) for m in out["first"]["messages"]] == [("1", "a", "hi"), ("2", "group", "hi")]
    assert out["first"]["call"] is False and out["second"] == {"messages": [], "call": True}
    assert out["replies"] == ["sent", "sent", "the chat is closed", "the chat is closed", "the message is gone"]
    assert [where for where, *_ in out["sent"]] == ["a", "group"]
    _, message, options = out["sent"][0]
    assert message["body"] == "привет" and options == {"dontClearDraft": True}
    assert message["quote"]["id"] == 5 and message["quote"]["authorAci"] == "who"


class FakeChannel:
    def __init__(self, installs=()):
        self.into, self.end = os.pipe()
        self.installs, self.asked = list(installs), []

    def install(self):
        if self.installs and (problem := self.installs.pop(0)):
            raise problem

    def drain(self):
        if host.select.select([self.into], [], [], 0)[0]:
            raise host.SignalQuit

    def run(self, code):
        self.asked.append(code)
        if "break" in code:
            raise RuntimeError("no such area")
        return {"messages": [], "call": False} if "look" in code else "sent"


@pytest.fixture
def served():
    folder = Path(tempfile.mkdtemp(dir="/tmp"))  # Sockets need a short path.
    server, channel = host.listen(folder / "s"), FakeChannel()
    ended = []

    def work():
        try:
            host.serve(channel, server)
        except host.SignalQuit:
            ended.append(True)

    thread = threading.Thread(target=work)
    thread.start()
    yield folder / "s", channel
    os.write(channel.end, b"x")
    thread.join(5)
    assert ended == [True]
    server.close()
    shutil.rmtree(folder)


def test_other_programs_can_only_look_and_reply(served):
    path, channel = served
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert chat.ask({"do": "look"}, path) == {"messages": [], "call": False}
    assert chat.ask({"do": "reply", "id": "1", "text": 'a "b"\n'}, path) == {"result": "sent"}
    assert channel.asked[-1] == 'signalTranslator.reply("1", "a \\"b\\"\\n")'
    with pytest.raises(OSError):
        chat.ask({"do": "run", "code": "x"}, path)
    assert len(channel.asked) == 2


def test_it_survives_bad_requests_and_a_reloaded_page(served):
    path, channel = served
    with pytest.raises((OSError, ValueError)):
        chat.ask({"do": "reply"}, path)
    with pytest.raises((OSError, ValueError)):
        chat.ask({"do": "reply", "id": "break", "text": ""}, path)
    assert chat.ask({"do": "look"}, path)["call"] is False


def test_the_channel_reads_answers_among_other_news(monkeypatch):
    monkeypatch.setattr(host.Channel, "_start", staticmethod(lambda *_: 1))
    channel = host.Channel()
    theirs, write = os.pipe()
    os.dup2(theirs, channel.into)
    os.close(channel.out)
    _, channel.out = os.pipe()
    os.write(write, b'{"method":"x"}\0{"id":1,"result":{"a":1}}\0')
    assert channel.ask("Test") == {"a": 1}
    os.write(write, b'{"id":2,"error":{"message":"refused"}}\0')
    with pytest.raises(RuntimeError, match="refused"):
        channel.ask("Test")
    os.close(write)
    with pytest.raises(host.SignalQuit):
        channel.ask("Test")
