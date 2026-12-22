# Make That Money

### [Open the app: janryusaryu.github.io/make-that-money](https://janryusaryu.github.io/make-that-money/)

**To add it to an iPhone Home Screen:** open the link above in **Safari**, tap the **Share** button, then **Add to Home Screen**. Always open it from the new icon.

---

This is a personal project, made for a family member who dances. Anyone is free to use it.

## What it does

- **Auditions:** every day around 5pm (UK time) it looks for new dance, acting, theatre, music video and modelling jobs on trusted UK sites. London and Essex come first, with the rest of the UK in its own tab. Nothing abroad.
- **Safety checks:** adverts that ask for money up front, give no company name, use a private address or only a chat app get a warning. Anything unsuitable for a young performer is never shown.
- **Good to check:** free UK extras agencies, street casting teams, open book agents, direct audition hubs and casting sites worth checking yourself, plus safe ways to beat paywalls.
- **Profile, CV and Pitch kit:** headshot, badges, text boxes with copy buttons, ready to send agent and casting email templates, and PDF or PNG CV export.
- **Job alerts:** one tap phone notifications whenever new London and Essex jobs arrive.

## Privacy

Your profile, headshot, CV and saved jobs stay on your own phone. Nothing you type is uploaded, so anyone who installs the app gets their own blank copy. Use **Back up profile** in the app to keep a copy. Turning on job alerts stores only an anonymous browser push token.

## Where the jobs come from

The daily search (`scripts/collect.py`) reads public listings on Casting Callback, The Stage Jobs, The Place, Dancing Opportunities (UK), Au-di-tions (UK Dance), East London Dance, One Dance UK and Arts Jobs. It follows each site's robots.txt rules, waits between requests and keeps only the job title, company, place, dates and a link. You always read and apply on the original site.

## Job alerts setup (one time for the owner)

1. In **Settings -> Secrets and variables -> Actions**, keep `VAPID_PRIVATE_KEY` and `PUSH_API_SECRET` set.
2. Anyone who installs the app on their Home Screen can now tap the bell icon and turn alerts on or off with one tap. No codes to copy.

## Running the search by hand

Go to **Actions -> Daily job search -> Run workflow**.
