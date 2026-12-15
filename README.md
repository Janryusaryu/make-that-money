# Make That Money

### [Open the app: janryusaryu.github.io/make-that-money](https://janryusaryu.github.io/make-that-money/)

**To add it to an iPhone Home Screen:** open the link above in **Safari**, tap the **Share** button, then **Add to Home Screen**. Always open it from the new icon.

---

This is a personal project, made for a family member who dances. Anyone is free to use it.

## What it does

- **Auditions:** every day at 5pm (UK time) it looks for new dance, acting, theatre, music video and modelling jobs on trusted UK sites. London and Essex come first, with the rest of the UK in its own tab. Nothing abroad.
- **Safety checks:** adverts that ask for money up front, give no company name, use a private address or only a chat app get a warning. Anything unsuitable for a young performer is never shown.
- **Good to check:** casting sites that need a login, to look at yourself.
- **Profile and CV:** headshot, badges and text boxes with copy buttons. Save the CV as a PDF or PNG.
- **Job alerts:** an optional phone notification when new London and Essex jobs arrive.

## Privacy

Your profile, headshot and saved jobs stay on your own phone. Nothing you type is uploaded, so anyone who installs the app gets their own blank copy. Use **Back up profile** in the app to keep a copy.

## Where the jobs come from

The daily search (`scripts/collect.py`) reads public listings on The Stage Jobs, The Place, One Dance UK and Arts Jobs. It follows each site's robots.txt rules, waits between requests and keeps only the job title, company, place, dates and a link. You always read and apply on the original site.

## Setting up job alerts (one time)

1. In **Settings → Secrets and variables → Actions**, add a secret called `VAPID_PRIVATE_KEY` with the private key you were given.
2. On the phone, open the app from the Home Screen, tap the bell and allow notifications. Copy the code it shows.
3. Add a second secret called `PUSH_SUBSCRIPTIONS` and paste the code in. For more than one phone, put the codes in a list: `[code1, code2]`.

## Running the search by hand

Go to **Actions → Daily job search → Run workflow**.
