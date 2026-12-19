# Finding Indian clients for Earshot

A prompt to paste into an AI assistant with web search (Claude, ChatGPT, Perplexity), plus the first message to send.
Run it once per segment and city, for example "D2C brands, Delhi NCR", then "dental clinics, Pune".

## Rules (read first)
- Collect only **business** contact details that the business itself publishes: its website, Google Maps listing, IndiaMART/JustDial page, or LinkedIn company page. No personal mobile numbers scraped from elsewhere.
- Every number and email needs a **source link**. If the AI cannot show where a number came from, don't use it.
- Contact people **one by one**, with a personal message. Bulk WhatsApp blasts get numbers banned, and unsolicited promotional calls run into TRAI's DND rules.
- If someone says no or asks you to stop, remove them from the list.

## The prompt

```
You are a B2B sales researcher. Find Indian businesses that would pay for an AI calling agent
that speaks Hindi and English (product page: https://earshot.manishmandal192.workers.dev/india).

What the agent does:
- Calls customers after a failed delivery, fixes the address or reschedules, tells the driver
- Confirms cash-on-delivery (COD) orders before shipping
- Sends appointment reminders and reschedules on the call
- Calls new leads within minutes and books a visit or sales call

Segment: [D2C e-commerce brands that offer COD / courier and logistics companies /
          clinic and dental chains / real estate developers / coaching and education]
Location: [city or region, e.g. Delhi NCR]
Find: 25 businesses.

Good fit (look for these signals):
- 10 to 200 employees (skip giants like Flipkart, Meesho, Apollo)
- Many customer calls: offers COD, ships across India, has several branches,
  runs ads for leads, or has reviews mentioning "no one picks up" or "delivery failed"
- Customers likely speak Hindi or Hinglish

For each business, give one row in a table with these columns:
1. Business name
2. Segment and city
3. Website
4. Why they fit: the specific signal you found, in one line
5. Business phone: only as published on their own website, Google Maps listing,
   IndiaMART or JustDial. Write "not found" if you can't find one. Never guess.
6. Business email: same rule
7. Decision maker: name and role (founder, operations head, customer support head)
   from their website or LinkedIn company page, or "not found"
8. Source links for the phone, email and decision maker
9. Confidence: high / medium / low

Rules:
- Only publicly listed business contact details. No personal numbers from other sources.
- Every contact detail must have a source link. No made-up data.
- Order the table from best fit to weakest.
After the table, list the 5 best fits and, for each, one sentence I could open my message with
that refers to something specific about their business.
```

## First message (WhatsApp or email, send one at a time)

English:
```
Hi [Name], I saw that [Business] [specific detail, e.g. ships COD orders across India].
We build AI calling agents that speak Hindi and English: they call customers after a failed
delivery, fix the address and tell the driver, so fewer parcels come back.
Here's a 40-second demo and pricing: https://earshot.manishmandal192.workers.dev/india
Would a 20-minute call this week be useful?
```

Hinglish:
```
Namaste [Name] ji, [Business] ke baare mein dekha, [specific detail].
Hum AI calling agents banate hain jo Hindi aur English dono mein baat karte hain: failed delivery
ke baad customer ko call karke address theek karte hain aur driver ko bata dete hain.
Demo aur pricing yahan hai: https://earshot.manishmandal192.workers.dev/india
Is hafte 20 minute ki call ho sakti hai?
```

## Track it
Keep a simple sheet: business, contact, date messaged, reply (yes / no / no reply), next step.
Follow up once after 3–4 days if there is no reply, then stop.
