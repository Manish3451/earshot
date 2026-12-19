# Finding clients in the US, UK, EU and Australia (email outreach)

## Who to target (not "founders" in general)
Startup founders are not Earshot's buyers. The buyers are **owners of small businesses that live on the phone**:
dental and medical clinics, physiotherapy, vets, home services (plumbing, HVAC, electricians, roofing),
law firms, salons/spas, real estate agencies, property managers. 2–50 staff, owner still answers to customers.
The pitch: **missed calls = missed customers. Earshot answers every call and books the appointment.**

## Rules by region (read before sending: this is a summary, not legal advice)

| Region | Cold B2B email to a business | Must have |
|---|---|---|
| USA (CAN-SPAM) | Allowed | Real name and address, honest subject, an unsubscribe line, act on opt-outs within 10 days |
| UK (GDPR + PECR) | Allowed to **company** emails (Ltd/LLP) under "legitimate interest" | Relevant offer, opt-out in every email. Sole traders/partnerships need prior consent: skip them |
| EU (GDPR + national laws) | Varies. **Germany and Austria: effectively needs prior consent, so skip.** France, Netherlands, Ireland: generally OK to company addresses with legitimate interest | Opt-out, say where you got their address if asked |
| Australia (Spam Act 2003) | Only to addresses the business **publishes itself**, relevant to their role. **Using harvesting software or harvested lists is illegal** | Identify yourself, unsubscribe line. Research by hand, no scraper |

What this means in practice:
- Use only **business** emails the business publishes (website, Google listing) or a B2B data provider that handles consent (Apollo, Hunter). No scraped personal emails, no LinkedIn scraping (against its terms, and accounts get banned).
- Every email: your real name, a real postal address, and "Reply 'no' and I won't email again."
- Send by hand, **20–30 a day maximum**, each with a personal first line. Bulk blasts land in spam and burn your domain.
- Send from a **separate domain** (e.g. `tryearshot.com`), not your main one, with SPF, DKIM and DMARC set up. Warm it up for 2 weeks before real volume.

## The research prompt (paste into an AI with web search)

```
You are a B2B lead researcher. Find small businesses that would pay for an AI phone receptionist:
it answers every call with a natural voice, books appointments, and hands off to staff when needed
(product page: https://earshot.manishmandal192.workers.dev).

Country / city: [e.g. Austin, Texas / Manchester, UK / Dublin, Ireland / Brisbane, Australia]
Industry: [dental clinics / physiotherapy / HVAC and plumbing / law firms / real estate agencies / salons]
Find: 25 businesses.

Good fit (look for these signals):
- 2 to 50 employees, independent (not a national chain or franchise HQ)
- Lives on the phone: "call to book", phone number prominent, emergency or after-hours service,
  online reviews that mention "couldn't get through", "no one answered", "voicemail"
- Owner or practice manager is named on the website

For each business, one row in a table:
1. Business name
2. City, country
3. Website
4. Why they fit: the specific signal, in one line (quote the review or page if possible)
5. Owner / decision maker: name and role, as shown on their own website or Google listing
6. Business email: ONLY an address published on their own website or Google listing.
   Write "not found" otherwise. Never guess or construct an address.
7. Source URL for the email and for the name
8. Company type if visible (Ltd, LLC, sole trader)
9. Confidence: high / medium / low

Rules:
- Only contact details the business itself publishes. No personal emails, no guessed patterns.
- Skip businesses in Germany or Austria, and UK sole traders.
- Every contact must have a source URL. No made-up data.
- Order from best fit to weakest.

After the table, for the 5 best fits, write one personal first line for an email that refers to
something specific (a review, a service they offer, their hours).
```

## The email (short, personal, plain text)

```
Subject: calls after hours at [Business]

Hi [Name],

I noticed [specific: a review saying they couldn't get through / you offer emergency call-outs].

We build AI receptionists that answer every call, in a natural voice, book the appointment
and hand anything tricky to your team. 40-second demo: https://earshot.manishmandal192.workers.dev

Worth a 15-minute call to hear it on your own business?

Manish
Earshot · [postal address]
Reply "no" and I won't email again.
```

## Process
1. Run the prompt for one industry + one city (25 leads).
2. Check each row yourself: open the source link, confirm the email and name are on it.
3. Verify the emails with a bulk verifier (removes dead addresses so your domain isn't flagged).
4. Send 20–30 a day by hand. Follow up once after 4 days. Then stop.
5. Track: business, email, sent date, reply, opted out (never email opt-outs again).
