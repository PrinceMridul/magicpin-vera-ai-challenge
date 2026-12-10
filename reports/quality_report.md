# Submission quality report (auto-generated checks)

Columns: resolution = trigger/merchant/category/customer ids verified; ungrounded = numbers in the body not found in any context field or registered derivation (should be empty); placeholder = trigger payload carried no event details.

## T01 · active_planning_intent · m_006_southindiancafe_restaurant_bangalore
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: effort_externalization, specificity, single_binary
- ungrounded numbers: none · derived: [10.0, 15.0, 25.0, 127.0, 134.0]
- chars: 466

> Hi Suresh, here's a starter Corporate Thali you can edit: (1) 10-24 thalis/day @ ₹134 each (10% off your ₹149 retail), (2) 25+ thalis @ ₹127 each (15% off), (3) order on WhatsApp by 5pm the day before, delivered for lunch to offices in Indiranagar. You're already at 18 thali orders/day, so a single 25-thali office would more than double weekday volume without new walk-ins. Want me to turn it into a 3-line WhatsApp pitch for office admins + a GBP post? Reply YES.

## T02 · active_planning_intent · m_008_zenyoga_gym_chennai
- resolution: OK · category `gyms` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: effort_externalization, specificity, single_binary
- ungrounded numbers: none · derived: none
- chars: 420

> Hi Padma, here's the kids yoga summer camp draft, built on what we discussed: 4-week program, 3 classes/week, age 7-12, ₹2,499. Lead with what parents already trust you for: 9 reviews this month praise instructor quality and 6 reviews this month praise small classes. Your 95 active members are the easiest first audience — no ad spend needed. Want me to draft the GBP post + a WhatsApp note for your members? Reply YES.

## T03 · appointment_tomorrow · m_019_karim_salon_lucknow → c_075_aditya_for_m_019_karim_salon_lucknow
- resolution: OK · category `salons` · send_as `merchant_on_behalf` · cta `binary_confirm_cancel` · placeholder payload: True
- source: deterministic · consent: reminder_opt_in · levers: low_friction
- ungrounded numbers: none · derived: none
- chars: 195

> Hi Aditya, Karim's Salon, Alambagh here. Just a reminder that your appointment with us is tomorrow. 🙂 Reply YES to confirm, or tell us if you'd like to reschedule and we'll find you another slot.

## T04 · appointment_tomorrow · m_020_renu_salon_lucknow → c_080_riya_for_m_020_renu_salon_lucknow
- resolution: OK · category `salons` · send_as `merchant_on_behalf` · cta `binary_confirm_cancel` · placeholder payload: True
- source: deterministic · consent: reminder_opt_in · levers: low_friction
- ungrounded numbers: none · derived: none
- chars: 206

> Namaste Riya ji, Beauty Lounge by Renu, Gomti Nagar se. Kal aapka appointment hai — bas yaad dila rahe the. 🙂 Confirm karne ke liye YES likhiye, ya time badalna ho to bata dijiye — hum naya slot rakh denge.

## T05 · category_seasonal · m_009_apollo_pharmacy_jaipur
- resolution: OK · category `pharmacies` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: specificity, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 464

> Hi Ramesh, the summer 2026 demand shift is showing up: ORS +40%, sunscreen +38%, anti-fungal +45%, while cold & cough -60% (Multi-pharmacy aggregate Apr 2026). Worth a quick shelf reset this week: move ORS + sunscreen to counter visibility; cold/cough to back shelf. With 68% of your customers buying repeatedly, a short 'summer essentials' WhatsApp with your Free Home Delivery > ₹499 can move stock without discounting. Want me to draft that WhatsApp? Reply YES.

## T06 · cde_opportunity · m_001_drmeera_dentist_delhi
- resolution: OK · category `dentists` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: specificity, curiosity, low_friction
- ungrounded numbers: none · derived: none
- chars: 393

> Dr. Meera, IDA Delhi has a CDE session on Sat 2 May, 7pm: “Digital impressions — 2026 state of the art”. Speaker: Dr. R. Mehta. Covers Primescan 2, Trios 5, and CAD/CAM workflow ROI for solo practices. 2 CDE credits; free for IDA members; ₹500 for non-members. Relevant to the aligner work you flagged earlier. Want me to send you the registration details and a reminder on the day? Reply YES.

## T07 · chronic_refill_due · m_009_apollo_pharmacy_jaipur → c_013_grandfather_for_m009
- resolution: OK · category `pharmacies` · send_as `merchant_on_behalf` · cta `binary_confirm_cancel` · placeholder payload: False
- source: deterministic · consent: scope:refill_reminders · levers: specificity, low_friction
- ungrounded numbers: none · derived: none
- chars: 462

> Namaste 🙏 Apollo Health Plus Pharmacy, Malviya Nagar se. Sharma ji ki 3 regular medicines — metformin, atorvastatin, telmisartan — 28 Apr ko khatam hone wali hain (last refill 26 Mar). Same dose ka pack ready rakh sakte hain. Senior Citizen 15% OFF lagega, aur free home delivery > ₹499 saved address par. Atorvastatin ka batch hum current recall list se check karke hi denge. Dispatch karne ke liye CONFIRM likhiye; dose mein koi badlav ho to pehle bata dijiye.

## T08 · chronic_refill_due · m_011_dr_sameer_dentist_bangalore → c_044_vivaan_for_m_011_dr_sameer_dentist_bangalore
- resolution: OK · category `dentists` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: reminder_opt_in · levers: decision_quality, trust
- ungrounded numbers: none · derived: none
- chars: 331

> Dr. Sameer, Vivaan (5 visits, last on 1 Apr, ₹4,900 lifetime) is flagged for a chronic refill reminder, but there's no prescription detail on file, so I haven't messaged them — a vague reminder from Bright Smile Dental would do more harm than good. Vivaan ko Bright Smile Dental ki taraf se ek chhota check-in bhej doon? Reply YES.

## T09 · competitor_opened · m_001_drmeera_dentist_delhi
- resolution: OK · category `dentists` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: loss_aversion, specificity, effort_externalization
- ungrounded numbers: none · derived: [100.0]
- chars: 402

> Dr. Meera, a new competitor, Smile Studio, opened 1.3 km from you on 8 Apr. They're listing Dental Cleaning @ ₹199, ₹100 under your ₹299. I wouldn't match on price: your edge is trust. 5 reviews this month praise doctor manner (“Dr. Meera explains everything patiently”). The one gap they could exploit: 3 reviews mention wait time. Want me to draft a GBP post that leads with that strength? Reply YES.

## T10 · competitor_opened · m_006_southindiancafe_restaurant_bangalore
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: loss_aversion, specificity, effort_externalization
- ungrounded numbers: none · derived: [2.6]
- chars: 432

> Hi Suresh, our tracker flagged a new competitor listing opening in your area (Indiranagar). I don't have their offers yet, so no reason for a price reaction. You start from strength: 12,400 views in 30 days, 2.6x the metro casual dining average of 4,800; 42% repeat customers; 22 reviews this month praising thali quality. Want me to draft a GBP post pushing your Weekday Lunch Thali @ ₹149 so new searchers see it first? Reply YES.

## T11 · curious_ask_due · m_003_studio11_salon_hyderabad
- resolution: OK · category `salons` · send_as `vera` · cta `open_ended` · placeholder payload: False
- source: deterministic · consent: n/a · levers: asking_the_merchant, reciprocity, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 411

> Hi Lakshmi, quick one: calls are up 20% this week. Which service are people asking for most at Studio11 Family Salon right now — the stylist skill your reviews keep praising (12 this month: “Priya is the best for balayage”), the Haircut @ ₹99, the Hair Spa @ ₹499, or something new? Bas ek line mein bata dijiye — main use Google post + customers ke liye ready WhatsApp reply mein badal dungi. 5 minute ka kaam.

## T12 · curious_ask_due · m_006_southindiancafe_restaurant_bangalore
- resolution: OK · category `restaurants` · send_as `vera` · cta `open_ended` · placeholder payload: True
- source: deterministic · consent: n/a · levers: asking_the_merchant, reciprocity, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 306

> Hi Suresh, quick one. Your Weekday Lunch Thali @ ₹149 is clearly the anchor (22 reviews this month praise the thali) — what else is moving fastest at Mylari South Indian Cafe right now? Reply with one line and I'll turn it into a Google post + a ready WhatsApp reply for customers who ask. Takes 5 minutes.

## T13 · customer_lapsed_hard · m_007_powerhouse_gym_bangalore → c_010_rashmi_for_m007
- resolution: OK · category `gyms` · send_as `merchant_on_behalf` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: scope:renewal_reminders,winback_offers · levers: warmth, low_friction, no_commitment
- ungrounded numbers: none · derived: [8.0]
- chars: 354

> Hi Rashmi 👋 Karthik from PowerHouse Fitness, HSR Layout here. It's been about 8 weeks since your last session — completely normal, life gets busy, no judgment. Since weight loss was your focus, an easy way back: 3 FREE Trial Classes, no commitment. We can keep it to weekday evening slots like before. Want us to hold a spot for you this week? Reply YES.

## T14 · customer_lapsed_soft · m_014_dr_asha_dentist_chandigarh → c_055_reyansh_for_m_014_dr_asha_dentist_chandigarh
- resolution: OK · category `dentists` · send_as `merchant_on_behalf` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: scope:promotional_offers · levers: warmth, low_friction, no_commitment
- ungrounded numbers: none · derived: none
- chars: 246

> Hi Reyansh 👋 Asha Dental Care, Sector 17 here. We haven't seen you since your last visit on 1 Apr — after 5 visits with us, we'd love to have you back. A routine check-up is a simple next step. Want us to hold a spot for you this week? Reply YES.

## T15 · customer_lapsed_soft · m_049_komal_pharmacie_lucknow → c_193_reyansh_for_m_049_komal_pharmacie_lucknow
- resolution: OK · category `pharmacies` · send_as `merchant_on_behalf` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: scope:promotional_offers · levers: warmth, low_friction, no_commitment
- ungrounded numbers: none · derived: none
- chars: 255

> Hi Reyansh 👋 Daily Care Medicos, Alambagh se. Aapki last visit 1 Apr ko thi — 12 visits ke baad aapko miss kar rahe hain. 🙂 Regular medicines ya health essentials chahiye hon to bas list WhatsApp kar dijiye, hum ready rakh denge. Reply YES to get started.

## T16 · dormant_with_vera · m_004_glamour_salon_pune
- resolution: OK · category `salons` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: reciprocity, loss_aversion, low_friction
- ungrounded numbers: none · derived: none
- chars: 472

> Hi Anjali, it's been 38 days since we last spoke (last time it was about subscription expiry) — no pitch, just what your numbers say. Calls to Glamour Lounge Spa & Salon are down 30% this week, even though 1,200 people viewed your listing in the last 30 days. And 180 of your 380 customers this year haven't been back in 90+ days. With your plan lapsed 38 days ago, profile updates are paused too. Un 180 customers ke liye 'we miss you' WhatsApp draft kar doon? Reply YES.

## T17 · dormant_with_vera · m_029_anand_restaurant_chandigarh
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: reciprocity, loss_aversion, low_friction
- ungrounded numbers: none · derived: none
- chars: 337

> Hi Anand, it's been a while since we caught up — no pitch, just what your numbers say. Calls to Chai Point Cafe are down 21% this week, even though 2,189 people viewed your listing in the last 30 days. There's also no active offer on your listing to give viewers a reason to call. 'Free Delivery > ₹500' offer set up kar doon? Reply YES.

## T18 · festival_upcoming · m_003_studio11_salon_hyderabad
- resolution: OK · category `salons` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: timing_judgment, specificity, effort_externalization
- ungrounded numbers: none · derived: [2.1]
- chars: 343

> Hi Lakshmi, Diwali falls on 31 Oct — 188 days away, so it's too early for a promo, but the right time to plan it. Oct-Dec is your category's peak: primary wedding/festival season — bridal package bookings 4x baseline. Momentum is on your side: calls are up 20% this week. Aapke Hair Spa @ ₹499 par ek festive package draft kar doon? Reply YES.

## T19 · festival_upcoming · m_037_pooja_gym_bangalore
- resolution: OK · category `gyms` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: timing_judgment, specificity, effort_externalization
- ungrounded numbers: none · derived: [5.4]
- chars: 331

> Hi Pooja, a festival window is coming up on our calendar — for your category that's when repeat clients return to shape up. Momentum is on your side: calls are up 6% this week. Right now there's no active offer on your listing to convert that interest. 'Refer-a-friend: 1 month free for both' ko festive offer bana doon? Reply YES.

## T20 · gbp_unverified · m_010_sunrisepharm_pharmacy_lucknow
- resolution: OK · category `pharmacies` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: loss_aversion, specificity, effort_externalization
- ungrounded numbers: none · derived: [18.0]
- chars: 374

> Hi Vikas, Sunrise Medicos' Google profile is still unverified. Verified listings carry an estimated uplift of about 30% — on your current 14 calls a month, that's roughly 18. Verification is quick: Google confirms by postcard or a phone call. Once verified, your first offer becomes the next easy win. Verification request shuru karke step-by-step guide kar doon? Reply YES.

## T21 · ipl_match_today · m_005_pizzajunction_restaurant_delhi
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: contrarian_judgment, specificity, loss_aversion
- ungrounded numbers: none · derived: [275.0]
- chars: 575

> Hi Suresh, DC vs MI tonight at Arun Jaitley Stadium, 7:30pm. Before you plan a dine-in promo: Saturday IPL matches shift orders to home-watch parties; restaurant covers down 12% vs Saturday average (magicpin order data, Apr 2026). So tonight, play delivery — it's already 180 of your 275 orders this month. Your Buy 1 Pizza Get 1 Free (Tue-Thu) doesn't apply on a Saturday, so save it for the next weeknight match. With 4 late-delivery reviews this month, an extra rider for the match window is worth it. Aaj shaam ke liye match-night delivery post draft kar doon? Reply YES.

## T22 · milestone_reached · m_006_southindiancafe_restaurant_bangalore
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: social_proof, specificity, goal_gradient
- ungrounded numbers: none · derived: [5.0]
- chars: 336

> Hi Suresh, Mylari South Indian Cafe is 5 reviews away from 150 on Google (145 now). That's already above the 142-review metro casual dining average. And 22 reviews this month praise your thali quality. Easiest way to close the gap: a small table card + a WhatsApp nudge to regulars asking for a review. Want me to draft both? Reply YES.

## T23 · milestone_reached · m_032_mukesh_restaurant_pune
- resolution: OK · category `restaurants` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: social_proof, specificity, goal_gradient
- ungrounded numbers: none · derived: [2.1]
- chars: 397

> Hi Mukesh, a milestone just showed up on our tracker for Pizza Spot, and one stat deserves the credit: your listing converts 5.3% of viewers, 2.1x the 2.5% metro casual dining average. One leak to fix: views are up 14% this week but calls are down 24%. There's no active offer on your listing to turn that traffic into calls. 'Buy 1 Pizza Get 1 Free (Tue-Thu)' ko pehla offer bana doon? Reply YES.

## T24 · perf_dip · m_002_bharat_dentist_mumbai
- resolution: OK · category `dentists` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: loss_aversion, specificity, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 398

> Dr. Bharat, calls to Bharat Dental Care dropped 50% this week against your usual baseline of 12, and views are down 22% too. 30-day views are 980 vs the 1,820 metro solo practices average. Two fixable causes stand out: the listing is still unverified on Google, and there's no active offer giving searchers a reason to call. 'Dental Cleaning @ ₹299' offer + ek fresh post draft kar doon? Reply YES.

## T25 · perf_dip · m_023_sushma_salon_pune
- resolution: OK · category `salons` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: loss_aversion, specificity, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 521

> Hi Sushma, our monitor flagged a dip on The Beauty Bar's listing. Your 7-day numbers look steady (views +8%, calls +2%), so it's early. But at 22 calls in 30 days you're below the 28-call metro unisex salons average despite a strong 5.8% CTR (vs a 4% average) — people click, then don't call. Two fixable causes stand out: there's no active offer giving searchers a reason to call, and your plan lapsed 39 days ago, so posts and offer updates have stopped. 'Haircut @ ₹99' offer + ek fresh post draft kar doon? Reply YES.

## T26 · perf_spike · m_008_zenyoga_gym_chennai
- resolution: OK · category `gyms` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: specificity, momentum, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 352

> Hi Padma, calls to Zen Yoga Studio are up 15% this week (your usual baseline is 18). The likely driver is your kids yoga post — that's the format to repeat while interest is warm. Natural next step: open bookings for the plan we outlined (4-week program, 3 classes/week, age 7-12, ₹2,499). Want me to draft the booking post for it this week? Reply YES.

## T27 · perf_spike · m_010_sunrisepharm_pharmacy_lucknow
- resolution: OK · category `pharmacies` · send_as `vera` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: n/a · levers: specificity, momentum, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 419

> Hi Vikas, calls to Sunrise Medicos are up 5% this week. Good moment to lock that interest into repeat business: you have 60 chronic-Rx customers on file. Pharmacies with WhatsApp-based refill reminder + auto-delivery for chronic patients see 88% 12-month retention vs 27% for walk-in-only chronic customers (magicpin pharmacy data Apr 2026). Un 60 customers ke liye WhatsApp refill reminders set up kar doon? Reply YES.

## T28 · recall_due · m_001_drmeera_dentist_delhi → c_001_priya_for_m001
- resolution: OK · category `dentists` · send_as `merchant_on_behalf` · cta `multi_choice_slot` · placeholder payload: False
- source: deterministic · consent: scope:appointment_reminders,recall_reminders · levers: specificity, low_friction
- ungrounded numbers: none · derived: none
- chars: 299

> Hi Priya, Dr. Meera's Dental Clinic, Lajpat Nagar se. Aapki 6-month cleaning recall due hai — last visit 12 May ko hui thi. Aapke liye 2 weekday evening slots ready hain: Wed 5 Nov, 6pm ya Thu 6 Nov, 5pm. Cleaning ₹299 mein. Reply 1 pehle slot ke liye, 2 doosre ke liye, ya koi aur time bata dijiye.

## T29 · recall_due · m_008_zenyoga_gym_chennai → c_034_diya_for_m_008_zenyoga_gym_chennai
- resolution: OK · category `gyms` · send_as `merchant_on_behalf` · cta `binary_yes_no` · placeholder payload: True
- source: deterministic · consent: reminder_opt_in · levers: specificity, low_friction
- ungrounded numbers: none · derived: none
- chars: 284

> Hi Diya, Zen Yoga Studio, Mylapore here. It's been a while since your last visit on 1 Apr — after 9 visits with us, we'd love to keep you on track. When you're back, a Free Body Composition Analysis is on us so you can see where you stand. Reply YES and we'll share this week's slots.

## T30 · regulation_change · m_001_drmeera_dentist_delhi
- resolution: OK · category `dentists` · send_as `vera` · cta `binary_yes_no` · placeholder payload: False
- source: deterministic · consent: n/a · levers: specificity, loss_aversion, effort_externalization
- ungrounded numbers: none · derived: none
- chars: 462

> Dr. Meera, compliance heads-up with a 15 Dec 2026 deadline: DCI revised radiograph dose limits (Dental Council of India circular 2026-11-04). Maximum dose per IOPA exposure drops from 1.5 mSv to 1.0 mSv. E-speed film passes at the new limit; D-speed does not. Digital RVG sensors unaffected. Suggested step: audit your X-ray setup before Dec 15; document E-speed or RVG in your SOPs. Want me to draft a 1-page audit checklist + SOP note for your team? Reply YES.
