"""Ops can select/join a Call handoff and reply like WhatsApp."""

from __future__ import annotations

from app.handoff.service import (
    agent_reply_to_session,
    create_handoff,
    get_handoff,
    join_call_handoff,
    list_session_messages,
    post_agent_message,
)
from app.agents.orchestrator import ensure_session
from app.tenancy import set_shop_id


def main() -> int:
    set_shop_id("aura")
    sess = ensure_session("voice", phone="+15551239999", session_id=None)
    sid = sess["session_id"]
    ticket = create_handoff(
        sid,
        "user_requested",
        "HANDOFF BRIEFING (user_requested)\nChannel: voice · action=join_call\nWhat they want: Return help",
        {
            "channel": "voice",
            "phone": "+15551239999",
            "customer": {"name": "Test Caller", "phone_e164": "+15551239999"},
            "session_id": sid,
            "action": "join_call",
            "customer_want_items": ["Return help"],
            "already_done_items": ["Opened handoff"],
        },
    )
    hid = ticket["id"]
    print("handoff", hid, "session", sid)

    joined = join_call_handoff(hid, note="test join")
    assert joined.get("ok"), joined
    assert joined.get("channel") == "voice", joined
    assert "session_id=" in (joined.get("console_url") or ""), joined
    print("OK join_call_handoff")

    # Same path Ops live desk uses
    posted = post_agent_message(sid, "Hi, I'm the human agent — I can help with your return.", handoff_id=hid)
    assert posted.get("ok"), posted
    print("OK post_agent_message on voice session")

    # Former blocked path must work now
    replied = agent_reply_to_session(hid, "Also confirming we kept your call open.", resolve=False)
    assert replied.get("ok"), replied
    assert replied.get("channel") == "voice", replied
    print("OK agent_reply_to_session on Call handoff")

    h = get_handoff(hid)
    assert h and h.get("status") == "open", h
    assert (h.get("payload") or {}).get("agent_joined") is True
    print("OK handoff still open + agent_joined")

    msgs = list_session_messages(sid, limit=50)
    agent_texts = [m["text"] for m in msgs if m.get("role") == "agent"]
    assert any("human agent" in t.lower() for t in agent_texts), agent_texts
    print("OK agent messages in Call thread:", len(agent_texts))
    print("SCORE 5/5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
