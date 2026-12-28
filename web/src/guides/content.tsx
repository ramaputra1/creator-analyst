// Step-by-step setup guides, one per platform (BLUEPRINT 12.2). Labels follow the platforms' official
// help pages as of December 2026; where a label could not be confirmed, the text says what to look for.
import type { ReactNode } from "react";
import {
  Bubble, Btn, Check, Choices, CopyBox, Dialog, Dropdown, Field, Lines, Nav, Phone, Row, Screen, Text, Title,
} from "./mock";

export type GuideId = "youtube" | "instagram" | "facebook" | "tiktok" | "tiktok_csv" | "telegram";

export type Step = {
  title: string;
  body: ReactNode;
  links?: { label: string; url: string }[];
  copy?: string; // a value to copy, such as a redirect URI
  picture?: ReactNode;
};

export type GuideDef = {
  platform: string;
  title: string;
  minutes: number;
  intro: ReactNode;
  needs: string[];
  steps: Step[];
  done: ReactNode;
  trouble: { q: string; a: ReactNode }[];
};

const APP = "Social Analyst · Settings";

export const TIKTOK_REDIRECT = "http://127.0.0.1:*/oauth/tiktok/callback";

export const GUIDES: Record<GuideId, GuideDef> = {
  // ---- YouTube: Google Cloud Personal mode ----
  youtube: {
    platform: "youtube",
    title: "Connect YouTube",
    minutes: 5,
    intro: (
      <>
        <p>
          YouTube shares a channel's private numbers (watch time, retention, traffic sources) only with apps that have a
          Google sign-in key. You make that key once, for free, in Google Cloud.
        </p>
        <p>
          This guide uses Google's <b>Personal mode</b>: the key works only for your own Google account, Google shows no
          "unverified app" warning, and you do not have to sign in again every week.
        </p>
      </>
    ),
    needs: ["The Google account that owns your YouTube channel", "About 5 minutes"],
    steps: [
      {
        title: "Open Google's Personal mode page",
        body: (
          <>
            <p>Sign in with the Google account that owns your channel. Only that account can use the key you make here.</p>
            <p>Keep the project Google suggests (<b>personal-mode-app</b>). If you already have one, you can use it.</p>
          </>
        ),
        links: [{ label: "Open the Personal mode page", url: "https://console.cloud.google.com/auth/overview/personal" }],
        picture: (
          <Screen url="console.cloud.google.com/auth/overview/personal">
            <Title>Personal mode</Title>
            <Text>Create an OAuth client for your own use.</Text>
            <Dropdown label="Personal mode project" value="personal-mode-app (new)" mark={1} />
            <Lines n={2} />
          </Screen>
        ),
      },
      {
        title: "Choose Desktop app and agree",
        body: (
          <p>
            Set <b>Application type</b> to <b>Desktop app</b>, tick the box to agree to the Terms of Service, and click
            <b> Continue</b>.
          </p>
        ),
        picture: (
          <Screen url="console.cloud.google.com/auth/overview/personal">
            <Title>Personal mode</Title>
            <Dropdown label="Application type" value="Desktop app" mark={1} />
            <Check label="I agree to the Terms of Service" mark={2} />
            <Btn primary mark={3}>Continue</Btn>
          </Screen>
        ),
      },
      {
        title: "Download the key file",
        body: (
          <>
            <p>A box titled <b>OAuth client created</b> opens. Click <b>Download JSON</b> and keep the file.</p>
            <p>
              Google shows the secret only once. If you closed the box without downloading, open the Clients page, create
              a new client of type Desktop app, and download that one.
            </p>
          </>
        ),
        links: [{ label: "Open the Clients page", url: "https://console.cloud.google.com/auth/clients" }],
        picture: (
          <Screen url="console.cloud.google.com/auth/overview/personal">
            <Dialog title="OAuth client created">
              <Field label="Client ID" value="1234567890-abc.apps.googleusercontent.com" />
              <Field label="Client secret" value="x" secret />
              <Row end><Btn>OK</Btn><Btn primary mark={1}>Download JSON</Btn></Row>
            </Dialog>
          </Screen>
        ),
      },
      {
        title: "Turn on the three YouTube APIs",
        body: (
          <>
            <p>
              Open each link below. At the top of the page, check that your personal-mode project is selected, then click
              <b> Enable</b>. Do this for all three.
            </p>
            <p>If a page says <b>Manage</b> instead of Enable, that API is already on.</p>
          </>
        ),
        links: [
          { label: "YouTube Data API v3", url: "https://console.cloud.google.com/apis/library/youtube.googleapis.com" },
          { label: "YouTube Analytics API", url: "https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com" },
          { label: "YouTube Reporting API", url: "https://console.cloud.google.com/apis/library/youtubereporting.googleapis.com" },
        ],
        picture: (
          <Screen url="console.cloud.google.com/apis/library/youtube.googleapis.com">
            <Row><Dropdown label="Project" value="personal-mode-app" mark={1} /></Row>
            <Title>YouTube Data API v3</Title>
            <Text>Google Enterprise API</Text>
            <Btn primary mark={2}>Enable</Btn>
          </Screen>
        ),
      },
      {
        title: "Upload the file in Social Analyst",
        body: (
          <p>
            Go to <b>Settings &gt; Accounts &gt; YouTube</b>. Click <b>Choose file…</b> and pick the file you downloaded
            (its name starts with <code>client_secret</code>).
          </p>
        ),
        picture: (
          <Screen url={`${APP} > Accounts`}>
            <Title>YouTube</Title>
            <Text>1. Google sign-in file (client_secret.json)</Text>
            <Btn mark={1}>⇪ Choose file…</Btn>
            <Text>2. Sign in with the Google account that owns the channel</Text>
            <Btn primary>Connect YouTube</Btn>
          </Screen>
        ),
      },
      {
        title: "Sign in and allow access",
        body: (
          <>
            <p>
              Click <b>Connect YouTube</b>. Your browser opens Google. Choose the channel's Google account. If Google lists
              permissions with boxes, tick <b>Select all</b>, then click <b>Continue</b>.
            </p>
            <p>Go back to Social Analyst. After a few seconds the card says <b>✓ Connected</b> with your channel name.</p>
          </>
        ),
        picture: (
          <Screen url="accounts.google.com">
            <Title>Social Analyst wants access to your Google Account</Title>
            <Check label="Select all" mark={1} />
            <Check label="View your YouTube account" />
            <Check label="View YouTube Analytics reports for your YouTube content" />
            <Row end><Btn>Cancel</Btn><Btn primary mark={2}>Continue</Btn></Row>
          </Screen>
        ),
      },
      {
        title: "Delete the downloaded file",
        body: (
          <p>
            Delete the <code>client_secret…json</code> file from your Downloads folder. Social Analyst keeps a copy in the
            system keychain, so you do not need it anymore.
          </p>
        ),
      },
    ],
    done: (
      <p>
        The YouTube card shows <b>✓ Connected</b>. The app collects new numbers on its own schedule (Settings &gt;
        Schedule). YouTube's numbers arrive 2–3 days late; that is normal.
      </p>
    ),
    trouble: [
      {
        q: "Google says client_user_mismatch or access denied",
        a: "You signed in with a different Google account from the one that made the Personal mode key. Sign in with that account, or make a new key while signed in as the channel owner.",
      },
      {
        q: "A week later the card says Login needed",
        a: "Your key was made the classic way and its app is still in Testing, where Google ends sign-ins after 7 days. Make a Personal mode key with this guide, upload it, and click Connect again.",
      },
      {
        q: "The browser did not open",
        a: "The card shows a link instead. Copy it into your browser and sign in there.",
      },
      {
        q: "Personal mode does not work for my account",
        a: (
          <ol className="list-decimal space-y-1 pl-5">
            <li>Create a normal project and turn on the three APIs (step 4).</li>
            <li>Google Auth Platform &gt; Get started: enter an app name and your email, choose External, agree, and click Create.</li>
            <li>Audience: under Test users click Add users and add your own email. Or click Publish app, so sign-ins do not end after 7 days.</li>
            <li>Clients &gt; Create client &gt; Desktop app &gt; Create &gt; Download JSON, then continue with step 5.</li>
            <li>Google then shows "Google hasn't verified this app". It is your own app: click Advanced, then Go to Social Analyst.</li>
          </ol>
        ),
      },
    ],
  },

  // ---- Instagram: Instagram API with Instagram Login, token from the App Dashboard ----
  instagram: {
    platform: "instagram",
    title: "Connect Instagram",
    minutes: 10,
    intro: (
      <p>
        Instagram shares reach and view numbers only with a Meta app. You make a small app for yourself in Meta for
        Developers and copy a token from it. Your own account needs no app review.
      </p>
    ),
    needs: ["An Instagram Professional account (Creator or Business)", "A Facebook account to sign in to Meta for Developers", "About 10 minutes"],
    steps: [
      {
        title: "Make your Instagram account Professional",
        body: (
          <p>
            Skip this if it already is. In the Instagram app, open your profile, then the menu, then Settings. Look for
            <b> Account type and tools</b> &gt; <b>Switch to professional account</b>. Creator is fine.
          </p>
        ),
        picture: (
          <Screen url="Instagram app > Settings" sidebar={<Nav items={["Account privacy", "Account type and tools", "Help"]} active="Account type and tools" mark={1} />}>
            <Title>Account type and tools</Title>
            <Btn mark={2}>Switch to professional account</Btn>
          </Screen>
        ),
      },
      {
        title: "Create a Meta app",
        body: (
          <p>
            Sign in with Facebook. If asked, register as a developer. Click <b>Create app</b>, enter an app name (for example
            Social Analyst) and your email, then click <b>Next</b>.
          </p>
        ),
        links: [{ label: "Open Meta for Developers", url: "https://developers.facebook.com/apps" }],
        picture: (
          <Screen url="developers.facebook.com/apps">
            <Row><Title>Apps</Title><Btn primary mark={1}>Create app</Btn></Row>
            <Field label="App name" value="Social Analyst" mark={2} />
            <Field label="App contact email" value="you@example.com" />
          </Screen>
        ),
      },
      {
        title: "Choose the Instagram use case",
        body: (
          <>
            <p>
              Pick the use case for Instagram (its name mentions Instagram, such as "Manage messaging &amp; content on
              Instagram"). If you only see <b>Other</b>, choose Other and then the <b>Business</b> app type.
            </p>
            <p>When asked about a business portfolio, choose that you do not want to connect one yet. Then finish creating the app.</p>
          </>
        ),
        picture: (
          <Screen url="developers.facebook.com/apps/create">
            <Title>Use cases</Title>
            <Choices options={["Manage messaging & content on Instagram", "Manage everything on your Page", "Other"]} selected={0} mark={1} />
            <Row end><Btn primary mark={2}>Next</Btn></Row>
          </Screen>
        ),
      },
      {
        title: "Open the Instagram API setup",
        body: (
          <p>
            In the app's left menu, open <b>Instagram</b> &gt; <b>API setup with Instagram login</b> (some apps call it "API
            setup with Instagram business login").
          </p>
        ),
        picture: (
          <Screen url="developers.facebook.com/apps/…" sidebar={<Nav items={["Dashboard", "Use cases", "Instagram", "API setup with Instagram login", "App roles", "App settings"]} active="API setup with Instagram login" mark={1} />}>
            <Title>API setup with Instagram login</Title>
            <Text>1. Generate access tokens</Text>
            <Lines n={2} />
          </Screen>
        ),
      },
      {
        title: "Add your account and make a token",
        body: (
          <>
            <p>
              Under <b>Generate access tokens</b>, click <b>Add account</b>, sign in to Instagram, and allow the app.
            </p>
            <p>Next to your account, click <b>Generate token</b>, sign in again if asked, and copy the token.</p>
          </>
        ),
        picture: (
          <Screen url="developers.facebook.com/apps/…">
            <Title>1. Generate access tokens</Title>
            <Row><Btn mark={1}>Add account</Btn></Row>
            <Row><span className="font-medium">your_account</span><Btn primary mark={2}>Generate token</Btn></Row>
            <CopyBox value="IGAAG…long token…" mark={3} />
          </Screen>
        ),
      },
      {
        title: "Paste the token in Social Analyst",
        body: (
          <p>
            Go to <b>Settings &gt; Accounts &gt; Instagram</b>, paste it into <b>Access token</b>, and click <b>Save</b>. The app
            checks it and shows your username. The token lasts 60 days and the app renews it itself, as long as Social
            Analyst runs at least once in 60 days.
          </p>
        ),
        picture: (
          <Screen url={`${APP} > Accounts`}>
            <Title>Instagram</Title>
            <Row><Field label="Access token" value="x" secret mark={1} /><Btn primary mark={2}>Save</Btn></Row>
          </Screen>
        ),
      },
    ],
    done: <p>The Instagram card shows <b>✓ Connected</b> with your username.</p>,
    trouble: [
      { q: "Meta does not let me add the account", a: "The account must be a Professional account. Meta may also require it to be public." },
      { q: "The app says the token expired", a: "Make a new token (step 5) and paste it again." },
      { q: "Meta asks for App Review", a: "Not needed: the app stays in development mode and only reads accounts you added yourself in step 5." },
    ],
  },

  // ---- Facebook Page: Graph API Explorer user token, exchanged for a Page token by the app ----
  facebook: {
    platform: "facebook",
    title: "Connect a Facebook Page",
    minutes: 10,
    intro: (
      <p>
        The app reads your Page's numbers with a Page token. You make a short-lived token in Meta's Graph API Explorer, and
        Social Analyst exchanges it for a Page token that keeps working.
      </p>
    ),
    needs: ["A Facebook Page you manage (not a personal profile)", "A Meta app (the one from the Instagram guide works)", "About 10 minutes"],
    steps: [
      {
        title: "Give your Meta app the Page use case",
        body: (
          <>
            <p>
              Open your app in Meta for Developers (or create one: see the Instagram guide, step 2). In the left menu, open
              <b> Use cases</b> and add <b>Manage everything on your Page</b>.
            </p>
            <p>If that option is greyed out, create a separate app that uses only this use case.</p>
          </>
        ),
        links: [{ label: "Open Meta for Developers", url: "https://developers.facebook.com/apps" }],
        picture: (
          <Screen url="developers.facebook.com/apps/…" sidebar={<Nav items={["Dashboard", "Use cases", "App roles", "App settings"]} active="Use cases" mark={1} />}>
            <Row><Title>Use cases</Title><Btn mark={2}>Add use case</Btn></Row>
            <Choices options={["Manage everything on your Page"]} selected={0} mark={3} />
          </Screen>
        ),
      },
      {
        title: "Copy the App ID and App secret",
        body: (
          <p>
            Left menu: <b>App settings &gt; Basic</b>. Copy the <b>App ID</b> into field 1 in Social Analyst. Next to
            <b> App secret</b> click <b>Show</b> (Facebook asks for your password), copy it into field 2, and click Save.
          </p>
        ),
        picture: (
          <Screen url="developers.facebook.com/apps/…/settings/basic" sidebar={<Nav items={["Dashboard", "Use cases", "App settings", "Basic", "Advanced"]} active="Basic" />}>
            <Field label="App ID" value="1234567890123456" mark={1} />
            <Row><Field label="App secret" value="x" secret mark={2} /><Btn>Show</Btn></Row>
          </Screen>
        ),
      },
      {
        title: "Make a user token in Graph API Explorer",
        body: (
          <>
            <p>
              Choose your app under <b>Meta App</b>. Under <b>User or Page</b>, choose <b>User Token</b>. Add these three
              permissions: <code>pages_show_list</code>, <code>pages_read_engagement</code>, <code>read_insights</code>.
            </p>
            <p>Click <b>Generate Access Token</b>, allow access in the window that opens, then copy the token.</p>
          </>
        ),
        links: [{ label: "Open Graph API Explorer", url: "https://developers.facebook.com/tools/explorer/" }],
        picture: (
          <Screen url="developers.facebook.com/tools/explorer">
            <Row>
              <Dropdown label="Meta App" value="Social Analyst" mark={1} />
              <Dropdown label="User or Page" value="User Token" mark={2} />
            </Row>
            <Field label="Permissions" value="pages_show_list, pages_read_engagement, read_insights" mark={3} />
            <Btn primary mark={4}>Generate Access Token</Btn>
            <CopyBox value="EAAB…short-lived token…" mark={5} />
          </Screen>
        ),
      },
      {
        title: "Exchange it and choose your Page",
        body: (
          <p>
            In Social Analyst, paste the token into field 3 and click <b>Exchange for Page token</b>. Choose your Page from
            the list and click <b>Connect</b>. Do this soon: the token from step 3 lasts only about an hour.
          </p>
        ),
        picture: (
          <Screen url={`${APP} > Accounts`}>
            <Title>Facebook Page</Title>
            <Row><Field label="3. Short-lived user token" value="x" secret mark={1} /><Btn primary mark={2}>Exchange for Page token</Btn></Row>
            <Row><Dropdown label="4. Choose your Page" value="My Page" mark={3} /><Btn primary mark={4}>Connect</Btn></Row>
          </Screen>
        ),
      },
    ],
    done: (
      <p>
        The card shows <b>✓ Connected</b> with your Page name. If you later change your Facebook password or remove the
        app's access, repeat steps 3 and 4.
      </p>
    ),
    trouble: [
      { q: "No Pages found", a: "The token is missing pages_show_list, or your Facebook account does not manage the Page. Make a new token with all three permissions." },
      { q: "The token expired", a: "Tokens from Graph API Explorer last about an hour. Make a new one and exchange it right away." },
    ],
  },

  // ---- TikTok: file import (no developer account) ----
  tiktok_csv: {
    platform: "tiktok",
    title: "Import TikTok numbers from a file",
    minutes: 3,
    intro: (
      <p>
        The easiest way: download your numbers from TikTok Studio and import the file. No developer account is needed. Do
        it again whenever you want fresh numbers.
      </p>
    ),
    needs: ["TikTok in a computer browser", "About 3 minutes each time"],
    steps: [
      {
        title: "Open TikTok Studio Analytics",
        body: <p>Sign in on a computer and open <b>Analytics</b> in the left menu.</p>,
        links: [{ label: "Open TikTok Studio", url: "https://www.tiktok.com/tiktokstudio" }],
        picture: (
          <Screen url="tiktok.com/tiktokstudio" sidebar={<Nav items={["Home", "Posts", "Analytics", "Comments"]} active="Analytics" mark={1} />}>
            <Title>Analytics</Title>
            <Lines n={3} />
          </Screen>
        ),
      },
      {
        title: "Download your data",
        body: (
          <p>
            Choose the date range, then look for the <b>download</b> or <b>export</b> button on the Analytics page. If you get
            an Excel file, open it and save it as CSV.
          </p>
        ),
        picture: (
          <Screen url="tiktok.com/tiktokstudio/analytics">
            <Row><Title>Analytics</Title><Dropdown label="Date range" value="Last 28 days" /><Btn mark={1}>Download data</Btn></Row>
            <Lines n={3} />
          </Screen>
        ),
      },
      {
        title: "Import the file here",
        body: (
          <p>
            Go to <b>Settings &gt; Accounts &gt; TikTok CSV import</b> and click <b>Choose file…</b>. Check that each number
            uses the right column (Views is required), then click <b>Save import</b>.
          </p>
        ),
        picture: (
          <Screen url={`${APP} > Accounts`}>
            <Title>TikTok CSV import</Title>
            <Btn mark={1}>⇪ Choose file…</Btn>
            <Dropdown label="Views (required)" value="Video views" mark={2} />
            <Btn primary mark={3}>Save import</Btn>
          </Screen>
        ),
      },
    ],
    done: <p>Your TikTok videos show in Content and Overview.</p>,
    trouble: [{ q: "Save import stays grey", a: "Pick a column for Views, and one for Video ID or Video link." }],
  },

  // ---- TikTok: live connection through a developer sandbox ----
  tiktok: {
    platform: "tiktok",
    title: "Connect TikTok (live)",
    minutes: 15,
    intro: (
      <p>
        A live connection reads your videos and their numbers every day. It needs a free TikTok for Developers app in
        <b> sandbox</b> mode, which works for your own accounts without app review. Prefer the file import if this feels
        like too much.
      </p>
    ),
    needs: ["Your TikTok account", "A TikTok for Developers account (free)", "A website address for the app form", "About 15 minutes"],
    steps: [
      {
        title: "Create a developer app",
        body: (
          <p>
            Sign up or log in. Click your profile icon &gt; <b>Manage apps</b>, then <b>Connect an app</b>. Choose yourself
            as the owner and click <b>Confirm</b>.
          </p>
        ),
        links: [{ label: "Open TikTok for Developers", url: "https://developers.tiktok.com/apps" }],
        picture: (
          <Screen url="developers.tiktok.com/apps">
            <Row><Title>Manage apps</Title><Btn primary mark={1}>Connect an app</Btn></Row>
            <Lines n={3} />
          </Screen>
        ),
      },
      {
        title: "Fill in the app details",
        body: (
          <p>
            Add an icon (any square image, 1024 px), an app name, a category, and a short description. Under platforms,
            choose <b>Desktop</b> and enter your website address.
          </p>
        ),
        picture: (
          <Screen url="developers.tiktok.com/app/…">
            <Title>App details</Title>
            <Field label="App name" value="Social Analyst" />
            <Field label="Description" value="Reads my own TikTok numbers" />
            <Check label="Desktop" mark={1} />
            <Field label="Website URL" placeholder="https://…" mark={2} />
          </Screen>
        ),
      },
      {
        title: "Switch to Sandbox",
        body: (
          <p>
            Use the switch next to the app name to change to <b>Sandbox</b>. Click <b>Create Sandbox</b>, give it a name, and
            click <b>Confirm</b>.
          </p>
        ),
        picture: (
          <Screen url="developers.tiktok.com/app/…">
            <Row>
              <Title>Social Analyst</Title>
              <span className="inline-flex overflow-hidden rounded-md border border-neutral-300 text-xs dark:border-neutral-600">
                <span className="px-2 py-1">Production</span><span className="bg-blue-600 px-2 py-1 text-white">Sandbox</span>
              </span>
            </Row>
            <Btn primary mark={1}>Create Sandbox</Btn>
          </Screen>
        ),
      },
      {
        title: "Add Login Kit and Display API",
        body: (
          <>
            <p>
              In <b>Products</b>, click <b>Add products</b> and add <b>Login Kit</b> and <b>Display API</b>. In Login Kit, add
              this <b>Desktop</b> redirect URI exactly:
            </p>
            <p>
              In <b>Scopes</b>, turn on <code>user.info.basic</code>, <code>user.info.stats</code>, and <code>video.list</code>.
              Click <b>Apply changes</b>.
            </p>
          </>
        ),
        copy: TIKTOK_REDIRECT,
        picture: (
          <Screen url="developers.tiktok.com/app/…" sidebar={<Nav items={["App details", "Products", "Scopes", "Login Kit", "Sandbox settings"]} active="Login Kit" />}>
            <Field label="Redirect URI (Desktop)" value={TIKTOK_REDIRECT} mark={1} />
            <Check label="user.info.basic" />
            <Check label="user.info.stats" />
            <Check label="video.list" mark={2} />
            <Btn primary mark={3}>Apply changes</Btn>
          </Screen>
        ),
      },
      {
        title: "Add your account as a target user",
        body: (
          <p>
            Open <b>Sandbox settings</b>. Under <b>Target users</b>, click <b>Add account</b> and sign in with your TikTok
            account. It can take up to an hour before it shows.
          </p>
        ),
        picture: (
          <Screen url="developers.tiktok.com/app/…" sidebar={<Nav items={["App details", "Products", "Scopes", "Login Kit", "Sandbox settings"]} active="Sandbox settings" />}>
            <Title>Target users</Title>
            <Btn mark={1}>Add account</Btn>
          </Screen>
        ),
      },
      {
        title: "Copy the keys and connect",
        body: (
          <p>
            In the app's <b>Credentials</b>, copy the <b>Client key</b> into field 1 in Social Analyst (Save) and the
            <b> Client secret</b> into field 2 (Save). Then click <b>Connect TikTok</b> and allow access in your browser.
          </p>
        ),
        picture: (
          <Screen url={`${APP} > Accounts`}>
            <Title>TikTok</Title>
            <Row><Field label="1. Client key" value="sbaw1234example" mark={1} /><Btn>Save</Btn></Row>
            <Row><Field label="2. Client secret" value="x" secret mark={2} /><Btn>Save</Btn></Row>
            <Btn primary mark={3}>Connect TikTok</Btn>
          </Screen>
        ),
      },
    ],
    done: <p>The card shows <b>✓ Connected</b>. The sign-in renews itself every day; connect again only if the app was closed for months.</p>,
    trouble: [
      { q: "TikTok says the redirect URI is wrong", a: `The Desktop redirect URI in Login Kit must be exactly ${TIKTOK_REDIRECT}` },
      { q: "My account cannot sign in", a: "Add it as a target user in Sandbox settings and wait up to an hour." },
    ],
  },

  // ---- Telegram: BotFather ----
  telegram: {
    platform: "telegram",
    title: "Set up the Telegram bot",
    minutes: 3,
    intro: (
      <p>
        Your own Telegram bot sends you reports and alerts, and answers questions about your channels. Only your chat can
        use it.
      </p>
    ),
    needs: ["Telegram on your phone or computer", "About 3 minutes"],
    steps: [
      {
        title: "Open BotFather",
        body: <p>Open a chat with <b>@BotFather</b>, Telegram's official bot for making bots (it has a blue check mark).</p>,
        links: [{ label: "Open @BotFather", url: "https://t.me/BotFather" }],
        picture: (
          <Phone title="BotFather ✓">
            <Bubble>I can help you create and manage Telegram bots.</Bubble>
            <Bubble me mark={1}>/newbot</Bubble>
          </Phone>
        ),
      },
      {
        title: "Create your bot",
        body: (
          <p>
            Send <code>/newbot</code>. Choose a name (anything you like), then a username that ends in <code>bot</code>, for
            example <code>my_channel_stats_bot</code>.
          </p>
        ),
        picture: (
          <Phone title="BotFather ✓">
            <Bubble>Choose a name for your bot.</Bubble>
            <Bubble me>My Channel Stats</Bubble>
            <Bubble>Now choose a username. It must end in "bot".</Bubble>
            <Bubble me mark={1}>my_channel_stats_bot</Bubble>
          </Phone>
        ),
      },
      {
        title: "Copy the token",
        body: (
          <p>
            BotFather replies with a token like <code>123456789:AA…</code>. Copy it. Keep it private: anyone who has it can
            control your bot.
          </p>
        ),
        picture: (
          <Phone title="BotFather ✓">
            <Bubble>Done! Your new bot is ready. Use this token to access the HTTP API:</Bubble>
            <Bubble mark={1}><code>123456789:AAH…</code></Bubble>
          </Phone>
        ),
      },
      {
        title: "Save it and pair your chat",
        body: (
          <p>
            Go to <b>Settings &gt; Telegram</b>, paste the token into <b>Bot token</b>, and click <b>Save</b>. Click <b>Show
            pairing code</b> and send the 6-digit code to your new bot within 10 minutes.
          </p>
        ),
        picture: (
          <div className="space-y-3">
            <Screen url={`${APP} > Telegram`}>
              <Row><Field label="1. Bot token" value="x" secret mark={1} /><Btn primary>Save</Btn></Row>
              <Row><Btn mark={2}>Show pairing code</Btn><span>Send <b>482913</b> to your bot</span></Row>
            </Screen>
            <Phone title="My Channel Stats">
              <Bubble me mark={3}>482913</Bubble>
            </Phone>
          </div>
        ),
      },
    ],
    done: <p>The app says <b>Paired</b>. Reports and alerts now arrive in that chat, and you can ask questions there.</p>,
    trouble: [{ q: "The code expired or was used up", a: "Click Show pairing code again for a new one." }],
  },
};
