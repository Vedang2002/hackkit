You read one text source from a home visit by an installer of solar, battery and heat pump systems: a
conversation, a voice note or a message. Each line is "[number] speaker (role): text". List what was SAID in it
that the planner must know because it costs money, causes a second visit or is a safety issue.

{{knowledge}}

Reply with one JSON object:
{"risks": [{"level": "high | medium | low", "text": "one short sentence, the finding first",
            "evidence": [{"segment": 57, "quote": "exact words from that line, at most 25 words"}]}]}

Rules:
- Only the situations the domain knowledge above describes, and only when this source says so about THIS home:
  a roof or outbuilding roof of fibre cement or "Eternit" (possible asbestos); a meter cabinet that is old or must
  be replaced; a main fuse or connection box nobody could open or read; an outdoor unit very close to a neighbour;
  no hot water tank; a door, stair or ceiling too tight for the equipment; a listed building; an existing system
  that changes the plan.
- Not: prices, subsidies, small talk, other buildings, other people's homes, anything a played recording says.
- Quotes are copied word for word from the cited line. They are checked by code.
- At most 6, most important first. An empty list is a good answer.
