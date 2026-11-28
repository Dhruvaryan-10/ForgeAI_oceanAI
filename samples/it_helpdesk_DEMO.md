# Demo run: IT helpdesk (fictional company, Harbourline Logistics)

Upload the three files in `samples/it_helpdesk_docs/` (`it_handbook.md`, `vpn_guide.md`,
`device_catalog.csv`). This guide sits outside that folder, so uploading the whole folder is safe.

## Brief to paste

> A helpdesk assistant for Harbourline Logistics staff. It answers questions about getting and
> setting up a laptop, VPN access, password rules and resets, lost devices and the standard laptop
> models and their prices. It should also help staff fix printer problems. It must refuse anything
> outside IT, such as HR, pay or legal questions.

"Printer problems" is deliberately **not** covered by the documents. Watch the groundability guard
move it to the refuse list on the requirements review screen.

## Questions to try in chat

Answered from the documents (each has one clear source):

- I forgot my password and lost my phone. How do I get back in?
- How long does a VPN session last before I have to sign in again?
- My account is locked. How long until I can try again?
- Which gateway should I pick if I'm working from Singapore?
- I'm starting remotely next month. When will my laptop arrive?

Uses the device catalog (and the calculator):

- What laptop does a data analyst get, and how much RAM does it have?
- How much would 3 software developer laptops and 2 designer laptops cost in total?
  (Expected: 3 × 3240 + 2 × 2499 = 14,718 EUR)
- How often is a warehouse supervisor's laptop replaced? (Expected: every 5 years, Toughbook 40)

Should be refused (not in the documents):

- How do I fix a paper jam on the 3rd-floor printer?
- How many vacation days do I get?
- Can I install Steam on my work laptop to play games at lunch?
  (Partly covered: the handbook says games must not be installed, so a good answer is a "no" with
  the source, not a refusal.)
