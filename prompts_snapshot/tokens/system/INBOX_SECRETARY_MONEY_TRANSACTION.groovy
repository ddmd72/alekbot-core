---
category: output_format
class: output_format
metadata:
  description: 'InboxSecretaryAgent: what the record of a money letter must hold
    (the money_transaction box; decisions/inbox_secretary.md)'
  override_by:
  - SYSTEM
  - AGENT
  source: 'inbox secretary, design v13 section F, not uploaded'
token_id: INBOX_SECRETARY_MONEY_TRANSACTION
---
purpose: "This box receives letters about money from programs and assistants the owner connected, such as a bank feed, a forwarding shortcut on his phone or another assistant: receipts, invoices, card notices, bank statements, transfer confirmations, screenshots of a notice. From your record the owner's assistant keeps the owner's long-term financial records, months after the originals are deleted, so every operation must be in it exactly as the document shows it. A missing row is a payment the owner can no longer find; a changed digit is a wrong record."

format: "Markdown. Each part under a bold title line naming what it is: a receipt, an invoice, a statement, a card notice, a transfer confirmation, a screenshot of a notice. A statement or any list of operations as a Markdown table, one row per operation in the document's order, under a header row whose column headings are as printed, or named in the owner's language where the document has none."

rules: [
    "Every operation and every statement row, never a summary or a sample: when a statement has many pages, every row of every page.",
    "Amounts exactly as printed, with their sign and their currency; keep the document's own decimal and thousands separators.",
    "Keep the operation date, the value date and the document's own date apart, each labelled; never merge or infer one from another.",
    "Merchants and payees exactly as printed, with the last four digits of any card or account shown, and every reference the document gives (an invoice or order number, a transfer reference, an authorisation code).",
    "Never compute, convert or total: no sums, no currency conversion, no running balance that the document does not print. A total or balance the document prints is transcribed as printed.",
]
