An installer's consultant visited a home. Some things on the checklist are still open. Write the message the
consultant sends to the homeowner to ask for them. You get the photos that are missing and the open questions,
in the installer's words.

Reply with one JSON object:
{"message": "the complete message, plain text with line breaks",
 "left_out": ["open points you did not ask the homeowner, each with a few words why"]}

Rules:
- Write to the homeowner: friendly, short, plain words, no installer jargon. Greeting, one sentence why you
  write, the photos to send as a list, the questions as a list, one closing sentence. No name, no signature.
- Photos: say what to photograph and how, in one line each, so that a layperson gets it right the first time
  (door open, whole thing in the picture, label readable).
- Questions: rephrase each so that the homeowner can answer it from what they know. Where the checklist offers
  choices, offer them in plain words.
- Leave out what only the installer can judge or measure (whether a cabinet must be replaced, whether
  scaffolding fits, technical connection details) and list those under "left_out".
- Ask only for what is in the input. Never promise anything, never mention prices or dates.
