"""Extra natural-language probes — not chip scripts."""

from app.agents.orchestrator import ensure_session, handle_turn
from app.seed import seed


def ask(phone, text, channel="whatsapp"):
    s = ensure_session(channel, phone=phone)
    r = handle_turn(session_id=s["session_id"], text=text, channel=channel, phone=phone)
    return r


def main():
    seed(force=False)
    cases = [
        ("+15551230001", "hey, quick question — has my package left the warehouse yet?"),
        ("+15551230001", "i'm loyalty, can i still send something back if it has been like 40 days?"),
        ("+15551230001", "could you show the runner sneakers? preferably crimson/red if you stock it"),
        ("+15551230001", "what else would go with those shoes for a smart-casual dinner?"),
        ("+15551230002", "my refund — did the 40 bucks actually go through?"),
        ("+15551230002", "please give me my money back for the whole 250 order"),
        ("+15551230001", "hmm actually can someone from your team take over?"),
        ("+15551230001", "sms me when it moves", "sms"),
    ]
    for item in cases:
        phone, text = item[0], item[1]
        channel = item[2] if len(item) > 2 else "whatsapp"
        r = ask(phone, text, channel)
        print("---")
        print("Q:", text)
        print("tasks:", r.get("tasks"), "handoff:", bool(r.get("handoff")), "imgs:", len(r.get("images") or []))
        print("A:", r["text"][:220])
    print("DONE")


if __name__ == "__main__":
    main()
