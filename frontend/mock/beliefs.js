// Mock only. Hand-made from the T1 trap list in data/lab/answer_keys/transcript-1.md.
// Holds segment numbers and short value labels; quotes are read from the transcript at runtime.
// When the backend sends `history` per item (PLAN v4, S6), this file goes away.

// How an answer is known, strongest first. The backend will send the same words.
export const KINDS = {
  measured:       { label: 'Measured',      rank: 1 },
  corrected:      { label: 'Corrected',     rank: 2 },
  stated:         { label: 'Stated',        rank: 3 },
  guess:          { label: 'Guess',         rank: 4 },
  hearsay:        { label: 'Hearsay',       rank: 5 },
  wish:           { label: 'Wish',          rank: 6 },
  other_property: { label: 'Not this house', rank: 7 },
  other_person:   { label: 'Someone else',  rank: 7 },
  other_field:    { label: 'Different number', rank: 7 },
};

export const VISITS = {
  'transcript-1': {
    name: 'Becker house, first visit',
    roles: { 'Speaker 1': 'Consultant', 'Speaker 2': 'Homeowner', 'Speaker 3': "Homeowner's wife" },
    // Stretches of the conversation about another building. Greyed out on the timeline.
    elsewhere: [{ from: 305, to: 311, label: 'Rented house, 4 units' }, { from: 227, to: 231, label: 'PV at his company' }],
    history: {
      '9e6950c6-70b7-4121-acb7-f4a348826585': [
        { seg: 12, kind: 'stated', value: 'As soon as possible' },
        { seg: 294, kind: 'corrected', value: 'In 4-6 months', why: 'Homeowner gave a real date later' },
      ],
      'd9a11fbf-48f0-41ce-a06a-4ff3ad12a64b': [
        { seg: 211, kind: 'guess', value: 'Beaver tail' },
        { seg: 212, kind: 'corrected', value: 'Frankfurt pan tile', why: 'Consultant looked and corrected' },
      ],
      'faf31360-166e-49e0-b2e1-0448c2138fc5': [
        { seg: 208, kind: 'guess', value: 'About 25°' },
        { seg: 210, kind: 'measured', value: '28°', why: 'Drone measurement' },
      ],
      '4de79312-09c1-4786-af04-56ff91d32a12': [
        { seg: 99, kind: 'measured', value: 'Stairs about 85 cm' },
        { seg: 100, kind: 'measured', value: 'Basement door 72 × 192 cm', why: 'The door is narrower than the stairs' },
      ],
      'a2aa5384-bca5-49f5-8528-3055955fa440': [
        { seg: 133, kind: 'other_field', value: '7 m', why: 'That is the pipe run, not the neighbour' },
        { seg: 178, kind: 'guess', value: '"Not that close"' },
        { seg: 180, kind: 'stated', value: '10-20 m', why: 'Consultant: about 14 m' },
      ],
      '0c08e347-ba0f-481b-875a-622e45450818': [
        { seg: 229, kind: 'stated', value: 'No' },
        { seg: 231, kind: 'other_property', value: '17 + 83 kWp', why: 'Those are at his company' },
      ],
      'b9ff8b42-c19f-4c29-977e-0a5eaaf41984': [
        { seg: 268, kind: 'other_person', value: 'Yes, €25,000', why: "Brother's offer, another house" },
        { seg: 290, kind: 'wish', value: '"Getting more offers"', why: 'Plans to, has none yet' },
      ],
      '9e18fc3f-02f8-4064-bc94-9179ee9393de': [
        { seg: 139, kind: 'stated', value: 'Old cabinet' },
        { seg: 156, kind: 'stated', value: 'Yes', why: 'No room for PV, old fuses' },
      ],
      '95a7efc3-2acd-4307-a42a-d973f618f6bc': [
        { seg: 143, kind: 'hearsay', value: 'Three-family house', why: 'How it used to be' },
        { seg: 145, kind: 'stated', value: 'Single-family house' },
      ],
      '02312763-1094-45f4-89a8-7df62a843f2e': [
        { seg: 151, kind: 'stated', value: '1ESY1161204937' },
        { seg: 153, kind: 'other_field', value: '37,906', why: 'That is the meter reading, not its number' },
      ],
    },
    flags: [
      { level: 'high', seg: 156, item: '9e18fc3f-02f8-4064-bc94-9179ee9393de', text: 'Meter cabinet must be replaced: old fuses, no room for the PV meter.' },
      { level: 'high', seg: 162, item: '2dd18f63-5bfd-474b-81d0-f7a8f4ebc287', text: 'Main fuse is behind a closed cover. Its rating is unknown.' },
      { level: 'info', seg: 305, text: 'Talk about the rented 4-unit house was left out of this checklist.' },
    ],
  },
};
