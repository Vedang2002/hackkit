The consultant is on site and says something to the checklist copilot. Decide what it means for the checklist.
You get what was said, and the fields with their current answers.

Reply with one JSON object:
{"changes": [{"field": "F13", "value": ["exact option text"] for choice fields | "short text" for free text}],
 "keep_as_note": true | false}

Rules:
- "changes": only fields that what was said clearly settles: a correction ("the tiles are Frankfurt pan, not
  beaver tail"), a measurement, a reading, a direct answer. The consultant is the expert on site, so a clear
  statement wins over what is there now. Choice fields: the option text copied exactly, and only when an option really fits.
- Never change a field the statement does not clearly settle. Never guess.
- Free text: write the final text for the field. If the field already has text and this adds to it, include both.
- "keep_as_note": true if it contains information about the home or the customer beyond the changes you listed
  (it is then read like any other source); false for a pure correction or for anything not about the visit.
- One fact, one field: if a choice field takes the fact, do not also write it into a free-text field.
- A number on the boundary of two ranges ("about ten" with ranges 7-10 and 10-15): pick the range that starts with it.
