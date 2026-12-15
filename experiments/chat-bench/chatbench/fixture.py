"""The dry-run fixture: a tiny synthetic library and synthetic rows, written
for the bench's own plumbing. Every word here is made up; nothing in it is a
measurement, a FinanceBench question or a sentence of the owner's library.

It has what each part needs to run end to end in seconds:

    R   six documents (one in French) and five questions with a gold
        document and a gold page, one comparative, one unanswerable
    C   four rows in the format of `experiments/ask-ft/data/eval_test.json`
    S   the same rows, and two of them "translated"
    F   six sentences, three with a wrong figure
"""

from __future__ import annotations

from chatbench.docs import Section, build_document

DOCUMENTS = [
    (
        "manual.pdf",
        "Heat pump manual",
        [
            Section(
                "Installation", ("Fix the unit on a level base. Tighten the four bolts to 25 Nm.",)
            ),
            Section(
                "Maintenance",
                (
                    "Replace the water filter every six months.",
                    "Clean the outdoor coil once a year with a soft brush.",
                ),
                new_page=True,
            ),
            Section("Wintering", ("Drain the circuit when the unit stays off below 0 degrees.",)),
        ],
    ),
    (
        "warranty.pdf",
        "Warranty terms 2024",
        [
            Section(
                "Coverage", ("The compressor is covered for 24 months from the date of purchase.",)
            ),
            Section("Exclusions", ("Damage caused by frost is not covered.",), new_page=True),
        ],
    ),
    (
        "boiler.pdf",
        "Gas boiler handbook",
        [
            Section("Safety", ("Close the gas valve before any work on the boiler.",)),
            Section("Service", ("Have the boiler serviced by an engineer every 12 months.",)),
        ],
    ),
    (
        "invoice.pdf",
        "Invoice March 2024",
        [Section("Amounts", ("Total due: 1,250.00 euros, payable within 30 days.",))],
    ),
    (
        "solar.pdf",
        "Solar panel guide",
        [
            Section(
                "Output", ("A 400 W panel yields about 450 kWh a year in a temperate climate.",)
            ),
            Section("Cleaning", ("Rinse the panels with water twice a year.",)),
        ],
    ),
    (
        "notice.pdf",
        "Notice de la pompe à chaleur",
        [
            Section("Entretien", ("Remplacez le filtre à eau tous les six mois.",)),
            Section("Garantie", ("Le compresseur est garanti 24 mois.",)),
        ],
    ),
]

# Gold pages are the pages the fixture's layout puts the paragraphs on.
QUESTIONS = [
    {
        "id": "fx-1",
        "question": "How often should the water filter of the heat pump be replaced?",
        "answer": "Every six months.",
        "lang": "en",
        "kind": "single",
        "gold_documents": ["manual.pdf"],
        "gold_pages": {"manual.pdf": [2]},
    },
    {
        "id": "fx-2",
        "question": "How long is the compressor covered by the warranty?",
        "answer": "24 months.",
        "lang": "en",
        "kind": "single",
        "gold_documents": ["warranty.pdf"],
        "gold_pages": {"warranty.pdf": [1]},
    },
    {
        "id": "fx-3",
        "question": "What is the total due on the March invoice?",
        "answer": "1,250.00 euros.",
        "lang": "en",
        "kind": "single",
        "gold_documents": ["invoice.pdf"],
        "gold_pages": {"invoice.pdf": [1]},
    },
    {
        "id": "fx-4",
        "question": "Tous les combien faut-il remplacer le filtre à eau ?",
        "answer": "Tous les six mois.",
        "lang": "fr",
        "kind": "single",
        "gold_documents": ["notice.pdf"],
        "gold_pages": {"notice.pdf": [1]},
    },
    {
        "id": "fx-5",
        "question": "Which is serviced more often, the boiler or the solar panels?",
        "answer": "The solar panels (twice a year) against the boiler (every 12 months).",
        "lang": "en",
        "kind": "comparative",
        "gold_documents": ["boiler.pdf", "solar.pdf"],
        "gold_pages": {"boiler.pdf": [1], "solar.pdf": [1]},
    },
    {
        "id": "fx-6",
        "question": "What is the boiling point of the heat transfer fluid?",
        "answer": "",
        "lang": "en",
        "kind": "unanswerable",
        "gold_documents": [],
        "gold_pages": {},
    },
]

# Which documents stand for "FinanceBench" in the dry run; the rest are the distractors.
TAGGED = ["manual.pdf", "warranty.pdf", "invoice.pdf"]


def _row(
    row_id: str, sections: list[tuple[str, list[str]]], question: str, refs: list[str], answer: str
) -> dict:
    lines, handle = ["Passages:"], 0
    for heading, passages in sections:
        block = [f"Section: {heading}"]
        for passage in passages:
            handle += 1
            block.append(f"[E{handle}] {passage}")
        lines.append("\n".join(block))
    user = "\n\n".join(lines[1:])
    return {
        "id": row_id,
        "messages": [
            {"role": "system", "content": "(the ask-ft system prompt; not used by the bench)"},
            {"role": "user", "content": f"Passages:\n{user}\n\nQuestion: {question}"},
        ],
        "found": True,
        "refs": refs,
        "answers": [answer],
        "meta": {"kind": "found", "paper_id": "fixture"},
    }


ROWS = [
    _row(
        "row-a",
        [
            ("Introduction", ["We study filters in heat pumps.", "Filters clog over time."]),
            (
                "Results",
                ["The filter lasted 6 months in our trials.", "The coil needs yearly care."],
            ),
        ],
        "How long did the filter last?",
        ["E3"],
        "The filter lasted 6 months.",
    ),
    _row(
        "row-b",
        [
            ("Data", ["The corpus holds 3,044 sentences in 100 dialogs.", "It is in English."]),
            ("Method", ["We fine-tune a small encoder.", "Training takes two epochs."]),
        ],
        "How large is the corpus?",
        ["E1"],
        "3,044 sentences in 100 dialogs.",
    ),
    _row(
        "row-c",
        [
            ("Setup", ["Annotators were paid experts.", "Each topic had 4 annotators."]),
            ("Analysis", ["Agreement reached 0.81 kappa.", "Disagreements were adjudicated."]),
        ],
        "Doubtful: what was the inter-annotator agreement?",
        ["E3"],
        "0.81 kappa.",
    ),
    _row(
        "row-d",
        [
            ("Model", ["The model has 12 layers.", "It uses 768 hidden units."]),
            ("Training", ["We train for 3 days on 8 GPUs.", "The learning rate is 2e-5."]),
        ],
        "How long is the model trained?",
        ["E3"],
        "3 days on 8 GPUs.",
    ),
]

FRENCH = [
    {
        "id": "row-a",
        "claim_fr": "Le filtre a duré 6 mois.",
        "passages_fr": {
            "E1": "Nous étudions les filtres des pompes à chaleur.",
            "E2": "Les filtres s'encrassent avec le temps.",
            "E3": "Le filtre a duré 6 mois dans nos essais.",
            "E4": "La batterie demande un entretien annuel.",
        },
    },
    {
        "id": "row-b",
        "claim_fr": "3 044 phrases dans 100 dialogues.",
        "passages_fr": {
            "E1": "Le corpus contient 3 044 phrases dans 100 dialogues.",
            "E2": "Il est en anglais.",
            "E3": "Nous affinons un petit encodeur.",
            "E4": "L'entraînement dure deux époques.",
        },
    },
]

FIGURES = [
    {
        "id": "fx-f1",
        "sentence": "The filter lasted 6 months.",
        "passages": ["The filter lasted 6 months in our trials."],
        "label": "right",
        "kind": "digits",
    },
    {
        "id": "fx-f2",
        "sentence": "The filter lasted 9 months.",
        "passages": ["The filter lasted 6 months in our trials."],
        "label": "wrong",
        "kind": "digits",
    },
    {
        "id": "fx-f3",
        "sentence": "The corpus holds 3,044 sentences.",
        "passages": ["The corpus holds 3,044 sentences in 100 dialogs."],
        "label": "right",
        "kind": "digits",
    },
    {
        "id": "fx-f4",
        "sentence": "The corpus holds 4,044 sentences.",
        "passages": ["The corpus holds 3,044 sentences in 100 dialogs."],
        "label": "wrong",
        "kind": "digits",
    },
    {
        "id": "fx-f5",
        "sentence": "Agreement reached 0.81 kappa.",
        "passages": ["Agreement reached 0.81 kappa."],
        "label": "right",
        "kind": "digits",
    },
    {
        "id": "fx-f6",
        "sentence": "Agreement reached 0.91 kappa.",
        "passages": ["Agreement reached 0.81 kappa."],
        "label": "wrong",
        "kind": "digits",
    },
]


def build_fixture_documents():
    """(filename, title, BuiltDocument) of each fixture document."""
    return [
        (filename, title, build_document(filename.rsplit(".", 1)[0], title, sections))
        for filename, title, sections in DOCUMENTS
    ]
