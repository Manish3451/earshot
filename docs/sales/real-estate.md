# Pitching Earshot to real estate (India)

## The pain, in their words
Builders and brokers pay for every lead (Facebook/Instagram lead forms, 99acres, MagicBricks, Housing.com).
A lead who filled a form is hot for minutes, not days. If the sales team calls back after 3 hours, the buyer
has already spoken to 2 other builders, or doesn't pick up. **Every lead not called fast is ad money wasted.**

What the agent does for them:
```
New lead fills a form  →  AI calls within ~2 minutes (Hindi or English)
                      →  asks: budget, 2BHK/3BHK, location, when buying, home loan?
                      →  books a site visit  →  hot leads passed to the sales team
                      →  reminder call the day before the visit
                      →  re-calls old leads that went cold
```

## Who to call (best first)
1. **Developers with an ongoing project** (1–5 projects, not the giants like DLF or Godrej). They run ads all the time.
2. **Channel partners / big brokers** who run their own lead ads.
3. **Plot and farmhouse sellers** around growing cities. Lots of leads, small sales teams.

Ask for: owner, sales head, or marketing head (the one who pays for leads).

## Where to find them (free)
- **Facebook Ad Library** (facebook.com/ads/library): search "flats in Noida", "2BHK Pune", "plots Jaipur". Everyone listed is **paying for leads right now**: the best signal there is. Their page usually shows a phone number and website.
- **State RERA websites** (MahaRERA, UP RERA, HRERA, K-RERA…): every registered project lists the developer and contact details.
- **99acres / MagicBricks / Housing.com** builder pages, and Google Maps ("builders in Gurgaon").
- Use the prompt in `find-indian-clients.md` with segment "real estate developers".

## Cold call script (Hinglish)

**1. Opener**
> "Namaste, [Name] ji? Main Manish, Earshot se. Ek minute milega? Sell nahi kar raha, ek sawaal tha."

**2. Reason**
> "Maine dekha aap [project name] ke liye Instagram pe ads chala rahe ho."

**3. The question (then stay quiet)**
> "Jab koi lead form bharta hai, toh usko pehli call kitni der mein jaati hai?"

Follow-ups, one at a time:
- "Mahine mein lagbhag kitni leads aati hain?"
- "Ek lead aapko kitne ki padti hai, roughly?" (they always know their cost per lead)
- "Unmein se kitne site visit tak aate hain?"
- "Raat ko ya Sunday ko jo leads aati hain, unka kya hota hai?"

**4. One line**
> "Hamara AI har nayi lead ko 2 minute mein call karta hai, Hindi ya English mein. Budget, BHK, location poochta hai aur site visit book kar deta hai. Garam leads seedha aapki sales team ko."

**5. Ask**
> "15 minute ka Google Meet karein? Aapke project ke naam pe demo dikhaunga. Kal 4 baje ya parson 11 baje?"

**6. WhatsApp right after**
```
Namaste [Name] ji, abhi baat hui thi, thank you!
Demo: [day, time] Google Meet: [link]
Details: https://earshot.manishmandal192.workers.dev/india
— Manish, Earshot
```

## Do the maths with THEIR numbers (on the demo call)
```
leads per month        × cost per lead      = what they spend
leads not called fast  × cost per lead      = money wasted
1 extra site visit → how many bookings? → what's one booking worth?
```
Say it back: "Aap mahine ka ₹[X] leads pe kharch karte ho, aur unmein se aadhi ko time pe call nahi jaati." Use their numbers only. Never invent a statistic.

## Objections

| They say | You say |
|---|---|
| "Hamari tele-calling team hai." | "Team ke liye hi hai. AI pehli call turant kar dega, raat aur Sunday bhi. Team sirf garam leads pe time lagayegi." |
| "Buyer AI se baat nahi karega." | "Demo mein aap khud buyer ban ke baat kariye, phir decide kariye." |
| "Leads toh CRM mein aati hain." | "Setup week mein aapke lead source se connect karte hain." (only once that integration is built for them) |
| "Kitne ka?" | "₹7,999 se start, pehle 2 hafte free pilot. Ek extra booking hi poora saal pay kar degi." |

## Before you pitch: what still needs building
Today Earshot has demo cases for delivery, COD, address and clinic reminders, but **no real estate case**.
To demo properly you need:
1. **A real estate demo case:** the agent asks budget / BHK / location / timeline / loan, saves the answers,
   offers site-visit slots and books one, and hands hot leads to a person. (prompt + 2–3 new tools, about a day)
2. **Later, for a paying client:** a phone line for outbound calls (Exotel / Plivo) and a connection
   to their lead source (Facebook lead forms or their CRM), so calls start automatically.

Until (1) exists, use the Free talk case on the demo call only to show the voice quality, and say the
real estate flow will be set up for their project in the setup week.

## Rules
- The agent calls only people who filled a form asking to be contacted. Keep the form's consent text.
- Calling hours: daytime only (e.g. 9 am–9 pm).
- The agent says it's an AI assistant for [builder name] at the start.
