# Phase 4 Outreach Pack — DRAFTS ONLY

> **Nothing in this file has been sent.** Every message below is a
> draft for Maruf's approval, one recipient at a time. No contact
> details are invented — placeholders `[…]` must be filled from real
> sources before any send. Phase 4 gate: ≥50 alert subscribers,
> ≥20 verified reports, 4 weekly bulletins, ≥1 institutional
> conversation. Counters: `GET /api/public/impact` (live counts,
> zeros honest). Bulletin draft: `GET /api/public/bulletin/latest`
> (human approval before posting, every week).

## Honest talking points (use only these numbers)

- Live, free, Bangla+English, all **64 districts**, updated daily 07:00.
- EDSI v1.2 backtested on held-out **2025–2026 DGHS hospital
  admissions: outbreak AUC 0.736**, recall 0.770 at alert threshold
  (details + limitations: `/validation`). It is environmental
  suitability, **not** a case forecast, and it does not beat simple
  persistence — say so if asked.
- 14-day outlook per district with why-high factor breakdown.
- Forecasts are locked daily (immutable) for prospective scoring.
- Community reports are moderated before they count; locations are
  fuzzed to ~1.1 km; report details are sign-in only.
- Current impact numbers: read them live from `/api/public/impact`
  on the day you write — never quote from memory.

## Target categories (fill real names/contacts before sending)

| # | Category | Who (placeholder) | Goal | Channel |
|---|----------|-------------------|------|---------|
| 1 | PrSTU faculty | [CSE dept teacher / supervisor name] | Feedback + permission to demo | In person / email |
| 2 | Pirojpur municipality | [Mayor's office / health officer] | Pilot conversation | Letter + visit |
| 3 | Pirojpur Civil Surgeon office | [Civil Surgeon name] | Institutional conversation (gate) | Letter + visit |
| 4 | Local journalists | [Pirojpur/Barishal reporter names] | Coverage of weekly bulletin | Messenger/email |
| 5 | Dataset authors | Md Nakib Nasrullah (Kaggle dataset author) | Thank-you + validation feedback | Kaggle/GitHub |
| 6 | BDPolicyLab | [contact from their site] | Evidence note / collaboration | Email |

## Draft 1 — Institutional intro (English, email/letter)

Subject: Free 64-district dengue suitability early-warning — pilot conversation request (Pirojpur)

Dear [Name/Office],

I am Maruf Hossain, a CSE student at Pirojpur Science and Technology
University. I built **DengueSense Bangladesh**
(denguesense-flax.vercel.app), a free, Bangla-first system that
updates environmental dengue suitability (EDSI) for all 64 districts
every morning, with a 14-day outlook per district and moderated
community waterlogging reports.

The index is backtested against DGHS hospital admissions
(2025–2026 held-out outbreak AUC 0.736; full method and limitations
are public at /validation). It does not predict confirmed cases —
it flags where weather conditions favour Aedes breeding, so cleanup
and awareness can be timed earlier.

I would value a 20-minute conversation: could a weekly one-page
bulletin for Pirojpur (top-risk areas, 14-day outlook, prevention
actions) be useful to your office during dengue season? I can adapt
the format to what you actually need, at no cost.

Thank you for your time,
Maruf Hossain — [phone] — [email]

## Draft 2 — Institutional intro (Bangla)

বিষয়: বিনামূল্যে ৬৪ জেলার ডেঙ্গু উপযোগিতা আগাম-সতর্কতা — পিরোজপুরে পাইলট আলোচনার অনুরোধ

আসসালামু আলাইকুম [নাম/কার্যালয়],

আমি মারুফ হোসেন, পিরোজপুর বিজ্ঞান ও প্রযুক্তি বিশ্ববিদ্যালয়ের CSE
বিভাগের শিক্ষার্থী। আমি **DengueSense Bangladesh**
(denguesense-flax.vercel.app) তৈরি করেছি — একটি বিনামূল্যের,
বাংলা-প্রথম সিস্টেম যা প্রতিদিন সকালে ৬৪ জেলার পরিবেশগত ডেঙ্গু
উপযোগিতা (EDSI) হালনাগাদ করে, প্রতিটি জেলার জন্য ১৪ দিনের
আউটলুক ও যাচাইকৃত নাগরিক জলাবদ্ধতা প্রতিবেদনসহ।

সূচকটি DGHS হাসপাতাল ভর্তির তথ্যের বিপরীতে যাচাই করা
(২০২৫–২০২৬ পরীক্ষায় প্রাদুর্ভাব শনাক্তে AUC 0.736; পদ্ধতি ও
সীমাবদ্ধতা /validation পেজে প্রকাশ্য)। এটি নিশ্চিত রোগীর পূর্বাভাস
নয় — আবহাওয়া কোথায় এডিস মশার বংশবৃদ্ধির অনুকূল, তা আগেভাগে
জানিয়ে পরিষ্কার-পরিচ্ছন্নতা ও সচেতনতা সময়মতো শুরু করতে সাহায্য করে।

২০ মিনিটের একটি আলোচনার সুযোগ পেলে কৃতজ্ঞ থাকব: ডেঙ্গু মৌসুমে
পিরোজপুরের জন্য সাপ্তাহিক এক পৃষ্ঠার বুলেটিন (সর্বোচ্চ ঝুঁকির এলাকা,
১৪ দিনের আউটলুক, প্রতিরোধমূলক করণীয়) কি আপনাদের কাজে লাগবে?
আপনাদের প্রয়োজন অনুযায়ী ফরম্যাট সাজিয়ে দিতে পারব, সম্পূর্ণ
বিনামূল্যে।

ধন্যবাদান্তে,
মারুফ হোসেন — [ফোন] — [ইমেইল]

## Draft 3 — Faculty feedback request (short)

Sir/Madam, I have built DengueSense Bangladesh — a live 64-district
dengue environmental-suitability system with public validation
against DGHS admissions (AUC 0.736, /validation) and daily locked
forecasts for prospective scoring. I would value your criticism,
especially on the validation methodology, before I approach local
institutions. Demo: denguesense-flax.vercel.app/summary — 10 minutes
whenever you are free. — Maruf, CSE [batch/semester]

## Draft 4 — Journalist pitch (short, Bangla)

আসসালামু আলাইকুম, আমি পিরোজপুরের CSE শিক্ষার্থী মারুফ। ডেঙ্গু
মৌসুমের আগে ৬৪ জেলার আবহাওয়া-ভিত্তিক ডেঙ্গু উপযোগিতা প্রতিদিন
হালনাগাদ করে এমন একটি ফ্রি বাংলা সিস্টেম বানিয়েছি
(denguesense-flax.vercel.app), DGHS ভর্তির তথ্যে যাচাইকৃত
(AUC 0.736)। প্রতি সপ্তাহে পিরোজপুর/বরিশালের ঝুঁকি ও ১৪ দিনের
আউটলুক নিয়ে এক পৃষ্ঠার বুলেটিন দিতে পারি — সংখ্যাগুলো প্রকাশ্য
ও যাচাইযোগ্য। আগ্রহ থাকলে প্রথম বুলেটিনটি পাঠিয়ে দিই?

## Draft 5 — Dataset author thank-you

Hello [Name], thank you for publishing the Daily District-Level
Dengue Dataset of Bangladesh (CC BY-SA 4.0). I used it to backtest
DengueSense Bangladesh's EDSI index (held-out 2025–2026 outbreak
AUC 0.736; method, cross-checks vs official DGHS annual totals, and
limitations are public at denguesense-flax.vercel.app/validation,
with attribution). If you spot errors in how I used the data, I
would genuinely like to know. — Maruf Hossain (marufh-dev)

## Pilot reporter recruitment draft (Pirojpur, 20–50 reporters)

**Goal:** 20–50 trusted local reporters in Pirojpur district who
submit waterlogging / stagnant-water / mosquito reports weekly
during season. **Moderation SLA: every report reviewed within
24 hours**; only approved reports count publicly or affect scores.

Draft post (Bangla, Facebook/notice):

> 🦟 পিরোজপুরে ডেঙ্গু প্রতিরোধে স্বেচ্ছাসেবী রিপোর্টার খুঁজছি
>
> আপনার এলাকায় জলাবদ্ধতা, জমে থাকা পানি বা মশার উপদ্রব দেখলে
> ছবিসহ রিপোর্ট করুন DengueSense-এ — প্রতিটি রিপোর্ট যাচাই করে
> (২৪ ঘণ্টার মধ্যে) প্রকাশ করা হয়, আপনার অবস্থান ~১ কিমি
> এলাকায় সাধারণীকরণ করা হয়, ব্যক্তিগত তথ্য প্রকাশ হয় না।
> সাপ্তাহিক বুলেটিনে এলাকাভিত্তিক ঝুঁকি জানতে পারবেন।
> আগ্রহীরা কমেন্ট/ইনবক্স করুন। — মারুফ, PrSTU CSE

Recruitment rules: real people Maruf can vouch for first (classmates,
tuition students' guardians, shopkeepers near known waterlogging
spots); no fake accounts, no paid reports, no report quotas that
incentivise spam; weekly thank-you naming (with permission) in the
bulletin; remove reporters who submit staged/false reports.

## Tracking table template

| Date | Target | Category | Channel | Draft approved by Maruf? | Sent | Reply | Next step | Outcome |
|------|--------|----------|---------|--------------------------|------|-------|-----------|---------|
| | | | | ☐ | | | | |

## Weekly bulletin routine (gate: 4 bulletins)

1. Fetch `GET /api/public/bulletin/latest` (draft, Bangla + English text included).
2. Maruf reads, edits, approves — **never auto-post**.
3. Post manually to chosen channels; log date + link below.
4. Record counters from `/api/public/impact` that week (subscribers,
   verified reports) to track the Phase 4 gate honestly.

| Week | Bulletin date | Approved | Posted where | Link | Subscribers | Verified reports |
|------|---------------|----------|--------------|------|-------------|------------------|
| 1 | | ☐ | | | | |
| 2 | | ☐ | | | | |
| 3 | | ☐ | | | | |
| 4 | | ☐ | | | | |
