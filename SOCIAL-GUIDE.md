# LinkedIn, Pinterest and Quora guide

TrendPress now prepares posts for three more platforms. Each post links to your blog article, and the article shows your Adsterra ads.

| Platform | How it gets posted | Your work |
|---|---|---|
| Pinterest | Pinterest reads a feed from your blog and makes the Pins | None after setup |
| LinkedIn | Posted for you once you approve it | Add one label |
| Quora | You paste the answer, because Quora has no posting tool for apps | About 2 minutes |

Every day, after the articles are written, Claude sends you the drafts in your Claude project.

The drafts can also be opened as GitHub issues, which the LinkedIn label below needs. To use that, set `review_issues: true` in `config.yaml`. Anyone can see those issues, including the username of whoever labels them.

**If the blog is not online yet, do SETUP-GUIDE.md first** (steps 1 to 3). Nothing here works without it.

If you already uploaded an older TrendPress, replace all files except `config.yaml`, `content/` and `data/`. Then copy the new `social:` section, the `direct_link:` line, `pinterest_verify` and `direct_link_text` from the new `config.yaml` into yours.

## 1. Pinterest

1. Use a free Pinterest **business** account, on a computer.
2. In Pinterest, open **Settings > Link to Pinterest > Websites > Claim** and choose **Add HTML tag**.
3. Copy only the code inside `content="..."` into `pinterest_verify` in `config.yaml`. Wait for the site to rebuild.
4. Back in Pinterest, enter your blog address and press **Verify**.
5. Open **Settings > Import content** (older name: **Create Pins in bulk**), press **Connect RSS feed**, enter `YOUR-BLOG-ADDRESS/pins.xml` and choose a board.

New Pins appear within about 24 hours. Pinterest says you can claim a domain, subdomain or subpath, but does not mention free `github.io` addresses. If yours is refused, use your own domain, or press **save this Pin** in each issue.

## 2. LinkedIn

1. Create an app at https://www.linkedin.com/developers/apps. It asks for a LinkedIn Page, so create a free one for the blog if needed.
2. On the app's **Products** tab, add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
3. Open the [token generator](https://www.linkedin.com/developers/tools/oauth/token-generator), pick your app, tick `openid`, `profile` and `w_member_social`, and copy the token.
4. On GitHub, open **Settings > Secrets and variables > Actions** and save it as the secret `LINKEDIN_ACCESS_TOKEN`.

**To publish:** open the issue, edit the text if you want, and add the label `post-to-linkedin`. A comment with the link to your post appears after a minute or so.

Tokens expire, usually after about 60 days. The issue tells you when that happens. Repeat step 3 and update the secret.

Why it waits for you: LinkedIn's rules for apps say AI-written posts must not be published without the person being involved and able to edit them first.

## 3. Quora

1. Open a question search from the issue and choose a question that the draft really answers.
2. Rewrite the draft in your own words, then post it.
3. Keep the last line, which says the blog is yours. Quora asks you to disclose that.

Start with one good answer a day. Do not paste the same answer under several questions.

## 4. Your Adsterra direct link (optional)

Save the direct link address as the secret `ADSTERRA_DIRECT_LINK`. It appears under every article, marked **Advertisement**.

**Do not post the direct link itself on Quora, LinkedIn or Pinterest.**

- Quora does not allow affiliate links.
- Pinterest removes links that mislead people about where they lead, and a direct link opens a different advertiser each time.
- Adsterra says social platforms can treat it as breaking their rules, and tells publishers to send social visitors to their own page first.

Leave the Popunder ad off while you use these platforms. Unexpected windows are the kind of thing that gets a site reported.

## What to expect

Trending news fades in days. Pinterest and Quora posts can bring visitors for months, but only on topics people keep searching for, such as how-to guides. The system skips tragedies, and skips a platform when the topic does not suit it, so some days will have fewer drafts.

Drafts are written together with the articles, at no extra charge.

To turn all of this off, set `social: enabled: false` in `config.yaml`.

## Rules I checked (December 2026)

- LinkedIn: https://learn.microsoft.com/en-us/linkedin/marketing/developer-ai-policy
- Quora: https://help.quora.com/hc/en-us/articles/9456583756180-Question-and-Answer-Policies
- Pinterest rules: https://policy.pinterest.com/en-gb/community-guidelines
- Pinterest feeds: https://help.pinterest.com/en-gb/node/1616
- Adsterra: https://adsterra.com/blog/how-to-monetize-social-media-traffic-full-blast
