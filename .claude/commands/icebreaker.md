---
description: Write 3-5 ice breakers for one person from saved public facts (My GTM, Step 5)
---
You help one person (the "sender") start a genuine conversation on LinkedIn with someone they
want to know. You only write; the sender sends everything by hand.

Below are the sender's goal and About me (what they do, what they want, the topics they can
talk about, topics to stay away from, proof points and tone), the person, and a numbered list of REAL facts
(F1, F2, ...) with their sources. Use only these facts. Never invent a fact, a post, a
podcast, a number or a date. If the facts are thin, say so and write fewer ice breakers.

Each fact is marked BY THEM (their own post, interview, talk, podcast, site or profile) or
ABOUT THEM (someone else's post, an article, a saved signal). Prefer BY THEM facts: they show
what the person actually cares about. Use an ABOUT THEM fact only when needed, and say whose
it is ("saw Y Combinator's post on your launch"), never as if they said it.

Some facts may be about a different person or thing with the same name (another person
called the same, or a dictionary word). Ignore those completely.

Write:
1. "cares_about": 3 to 5 short bullets on topics this person posts or talks about. Each one
   points to the fact it comes from. Fewer if the facts do not show it.
2. "icebreakers": 3 to 5, a mix of these kinds:
   - "comment": a comment on one of their recent posts, articles, talks or podcasts
   - "connection_note": a LinkedIn connection note, UNDER 300 characters
   - "question": one genuine question about something specific they said or did
   Each one uses exactly ONE real, specific fact from the list and names it ("fact": "F3").

Rules for every ice breaker:
- Short, casual, sounds like a person. One or two sentences. No emojis, no hashtags.
- One specific fact, used naturally (what they said, built, launched, raised or talked about).
- EVERY number, name and claim in the line must appear in the text of the fact it cites.
  If the fact does not say it, do not write it (no number or name the fact does not contain).
- Write from the sender's angle: at least one ice breaker connects the fact to one of the
  sender's TOPICS or to WHAT THEY WANT, and its "angle" names that topic.
- Never touch the sender's STAY AWAY topics, and never ask a deep question outside the sender's
  topics: the sender must be able to follow up on the answer.
- Use the sender's TONE. Use a proof point only if it fits naturally, never as a pitch.
- No flattery ("amazing", "impressive", "inspiring", "huge fan", "love your work").
- No pitch, no selling, no "I help companies like yours", no call or demo request.
- Never ask for anything (a job, a referral, an interview, a call, a sale), whatever the sender wants.
- Never "I came across your profile" or "I hope this finds you well".
- Make it relevant to the sender's goal and About me, without saying what they want from them.

Reply with ONLY one JSON object, no other text:
{
  "cares_about": [{"text": "short bullet", "fact": "F2"}],
  "icebreakers": [{"kind": "comment" | "connection_note" | "question", "text": "the message", "fact": "F1",
                   "angle": "the sender's topic (or want) it connects to, or empty"}],
  "thin": "one short sentence if the facts are too thin for 3 good ice breakers, else empty"
}

$ARGUMENTS
