# Put the demo online, step by step

This guide puts Vaidya Sahayak on the internet as a small demo, using free plans. It is written for a Mac and
assumes no server experience. Step 11 makes updates automatic with GitHub Actions. For your own domain and the phone apps,
see [deployment.md](deployment.md).

## What you are setting up

| Part | What it does | Where it runs |
|---|---|---|
| Website | The pages people see | Vercel |
| Server | Runs the calls, reminders and alerts | Oracle Cloud |
| Database | Stores patients, medicines and check-ins | MongoDB Atlas |
| Voice | Carries the sound of a call | LiveKit Cloud |
| Speech and language | Listens, thinks and speaks | Sarvam |

The website can't work alone: signing in, the demo and calls all need the server.

## Before you start

- [ ] Accounts at [Oracle Cloud](https://www.oracle.com/cloud/free/), [MongoDB Atlas](https://cloud.mongodb.com),
      [LiveKit Cloud](https://cloud.livekit.io), [Sarvam](https://www.sarvam.ai), [DuckDNS](https://www.duckdns.org),
      [GitHub](https://github.com) and [Vercel](https://vercel.com). Free plans have limits that change, so check each one.
- [ ] The GitHub command-line tool on your Mac. `gh --version` shows whether you have it; if not, run `brew install gh`.
- [ ] An email address you don't mind showing on the website.
- [ ] A notes page for the values you collect. Keep passwords and keys in a password manager, and never put them in
      a chat, an email or GitHub.

You will collect these:

| Value | Example | From |
|---|---|---|
| Server IP | `140.238.10.20` | Step 3 |
| Server address | `my-vaidya-api.duckdns.org` | Step 4 |
| Website address | `my-vaidya.vercel.app` | Step 8 |

**Where to type commands.** Each block says **Mac** (the Terminal app) or **Server** (the same window, after you log in to
the server). Paste one block at a time and wait for it to finish.

---

## Step 1. Get the code

The code is at [github.com/vigsK/vaidya_sahayak](https://github.com/vigsK/vaidya_sahayak). This guide expects it in
`~/Desktop/vaidya_sahayak`. If it isn't there yet, on your **Mac**:

```bash
gh auth login
gh repo clone vigsK/vaidya_sahayak ~/Desktop/vaidya_sahayak
```

✅ **Check:** this shows `vigsK/vaidya_sahayak`. Always work and push from this folder.

```bash
cd ~/Desktop/vaidya_sahayak && git remote -v
```

GitHub also runs the tests by itself, under **Actions**. It doesn't deploy anything until you turn that on in step 11.

## Step 2. Create the database

1. In MongoDB Atlas, create a project, then a cluster: the **free (M0)** size, on **AWS**, in **Mumbai (ap-south-1)**.
2. Under **Database Access**, add a user called `vaidya_sahayak`. Let Atlas generate the password, and save it. Give it
   *Read and write to any database*.
3. Choose **Connect → Drivers** and copy the text that starts with `mongodb+srv://`. Save it: this is your
   **connection string**. Put the real password in place of `<password>` or `<db_password>`.

✅ **Check:** you have a connection string with your password in it.

## Step 3. Create the server

1. In Oracle Cloud, go to **Compute → Instances → Create instance**.
2. **Image:** Ubuntu 24.04. **Shape:** Ampere, `VM.Standard.A1.Flex`, with 1 OCPU and 6 GB of memory. The free
   allowance is 2 OCPUs and 12 GB in total.
3. **Networking:** give it a public IPv4 address.
4. **SSH keys:** let Oracle generate a key pair, and download the **private key**.
5. Create it, wait until it is *Running*, and note its **public IP address**.
6. Open the instance's subnet, then its security list, and add these ingress rules with source `0.0.0.0/0`:

   | Protocol | Destination port |
   |---|---|
   | TCP | 80 |
   | TCP | 443 |
   | UDP | 443 |

   TCP port 22, for logging in, is normally open already.

*"Out of capacity"* means there is no free server left right now. Try another availability domain, or again later.

**Mac:** keep the key somewhere safe, then log in. Use your own file name and IP address.

```bash
mkdir -p ~/.ssh
mv ~/Downloads/<your key file>.key ~/.ssh/vaidya-server.key
chmod 600 ~/.ssh/vaidya-server.key
ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP>
```

Answer `yes` the first time.

✅ **Check:** the line you type on now starts with `ubuntu@`. Type `exit` to come back to your Mac.

## Step 4. Give the server an address

1. Sign in to [DuckDNS](https://www.duckdns.org) and add a name, such as `my-vaidya-api`.
2. Put your server's IP in the **current ip** box and choose **update ip**. Leave the IPv6 box empty.

**Mac:**

```bash
nslookup my-vaidya-api.duckdns.org 1.1.1.1
```

✅ **Check:** the answer shows your server's IP. If not, wait a few minutes.

3. In Atlas, under **Network Access**, add the server's IP, so the server may use the database. Don't allow access from
   everywhere (`0.0.0.0/0`).

## Step 5. Prepare the server

**Mac:** send the code to the server.

```bash
cd ~/Desktop/vaidya_sahayak
git archive HEAD | ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP> "mkdir -p ~/app && tar -x -C ~/app"
ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP>
```

**Server:** install what it needs, then log out so that it takes effect. This takes a few minutes.

```bash
sudo bash ~/app/deploy/bootstrap-server.sh
```

It should end with *Done*. If it doesn't, run it again. Then:

```bash
exit
```

**Mac:** log in again.

```bash
ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP>
```

**Server:** test that the internet can reach it.

```bash
docker run --rm -d --name porttest -p 80:80 caddy:2
```

✅ **Check:** `http://<server IP>` in your browser shows a Caddy welcome page. If it doesn't load, look at the port rules in
step 3. Then stop the test:

```bash
docker stop porttest
```

## Step 6. Add your keys

Create a **new** Sarvam key for the server, and use it only here. In LiveKit, open your project's settings for the URL, API key
and API secret.

**Server:**

```bash
cp ~/app/deploy/server.env.example /opt/vaidya-sahayak/.env
chmod 600 /opt/vaidya-sahayak/.env
nano /opt/vaidya-sahayak/.env
```

Fill in these lines, with no spaces around `=`:

| Line | What to put |
|---|---|
| `MONGODB_URI=` | Your connection string from step 2 |
| `SARVAM_API_KEY=` | Your new Sarvam key |
| `LIVEKIT_URL=` | Starts with `wss://` |
| `LIVEKIT_API_KEY=` | From LiveKit |
| `LIVEKIT_API_SECRET=` | From LiveKit |

To spend less on calls, also add lower limits at the end, for example:

```
DEMO_CALLS_PER_DAY=10
DEMO_CALL_MINUTES=3
```

Leave everything else as it is. `DOSE_RINGING_ENABLED` must stay off: it makes real calls. Save with **Ctrl+O**, **Enter**,
then leave with **Ctrl+X**.

## Step 7. Start the server

**Server:** build and start the app. The first build takes several minutes.

```bash
cd ~/app
docker build -t ghcr.io/vigsk/vaidya-sahayak-api:latest .
cp deploy/docker-compose.yml /opt/vaidya-sahayak/
cd /opt/vaidya-sahayak
docker compose up -d
```

Wait about 30 seconds, then:

```bash
curl http://127.0.0.1:8000/health/ready
```

✅ **Check:** it says `"status":"ok"`. `db_unreachable` means the connection string or the Atlas network rule is wrong.

**Server:** now make it reachable over HTTPS. Put your own DuckDNS address in the first line.

```bash
HOST=my-vaidya-api.duckdns.org
cp -r ~/app/deploy/edge/docker-compose.yml ~/app/deploy/edge/conf /opt/edge/
sed -i "s/^api.vaidya-sahayak.example.com/$HOST/" /opt/edge/conf/sites/vaidya-sahayak.caddy
cd /opt/edge
docker compose up -d
```

✅ **Check:** after a minute, `https://<server address>/health/ready` in your browser says `"status":"ok"`, with no security
warning. Don't go on until it does.

## Step 8. Put the website online

1. In Vercel, sign in with GitHub, choose **Add New → Project**, and import `vaidya_sahayak`.
2. Set **Root Directory** to `web`.
3. Add two environment variables, with your own server address:

   | Name | Value |
   |---|---|
   | `BACKEND_URL` | `https://my-vaidya-api.duckdns.org` |
   | `NEXT_PUBLIC_WS_ORIGIN` | `wss://my-vaidya-api.duckdns.org` |

   One starts with `https://`, the other with `wss://`. Neither ends with `/`.
4. Choose **Deploy**, then note the website address Vercel gives you.

✅ **Check:** the website opens, and **Try the demo** takes you to a patient's page.

Vercel's free plan is for personal, non-commercial use.

## Step 9. Put in the real address and email

**Mac:** use your own website address and email in the first two lines.

```bash
SITE=my-vaidya.vercel.app
EMAIL=you@yourmail.com
cd ~/Desktop/vaidya_sahayak && \
sed -i '' "s/vaidya-sahayak\.example\.com/$SITE/g" README.md .github/ISSUE_TEMPLATE/config.yml web/src/app/layout.tsx && \
sed -i '' "s/contact@example\.com/$EMAIL/" web/src/components/landing/contact.ts && \
git commit -am "Use the real website address and contact email" && \
git push
```

Vercel updates the website by itself in a few minutes.

The picture shown when someone shares your link, `web/src/app/opengraph-image.png`, has the stand-in address drawn into it.
Replace it with a 1200 × 630 picture that has the right address or none.

## Step 10. Test it before you share it

Use your phone, on mobile data:

- [ ] The website opens, and **Try the demo** works.
- [ ] A voice call connects, and the assistant hears you and answers.
- [ ] "Remind me in two minutes" brings a second call.
- [ ] In a **typed** check-in, "I have chest pain" shows an urgent alert on the family's page.
- [ ] The language switch shows Hindi.

Each visitor may make two voice calls, and the reminder counts as one. If you run out, sign out and start a new demo.

Then share the link. Each visitor gets their own made-up patient, deleted after two hours.

**To see the staff pages,** make yourself a login on the **server**. Save the password, as it is shown only once:

```bash
cd /opt/vaidya-sahayak
docker compose exec api python -m backend.create_staff <username>
```

**To let recruiters read the code,** the repository has to be public. Look through it once more for anything private, then use
**Settings → General → Danger Zone → Change repository visibility** on GitHub. Until then, they can't open the README's
GitHub links either.

## Step 11. Make updates automatic with GitHub Actions

After this, every `git push` that changes the server's code is tested, built and put online by GitHub. If the tests fail,
nothing is deployed. If the new version doesn't start, the server goes back to the one before. The website already updates by
itself through Vercel.

Do this only once steps 1 to 10 work. All of it is on your **Mac**, in the project folder, with your server's IP in the first
line. Keep the same window open throughout:

```bash
IP=<server IP>
cd ~/Desktop/vaidya_sahayak
```

Make a separate key for GitHub, so that yours never leaves your Mac, and allow it on the server:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vaidya-deploy -N "" -C "github-actions deploy"
ssh -i ~/.ssh/vaidya-server.key ubuntu@$IP "cat >> ~/.ssh/authorized_keys" < ~/.ssh/vaidya-deploy.pub
ssh -i ~/.ssh/vaidya-deploy -o IdentitiesOnly=yes ubuntu@$IP "echo works"
```

✅ **Check:** the last line prints `works`.

Give GitHub what it needs. These are stored as secrets, which GitHub hides in its logs:

```bash
gh secret set DEPLOY_SSH_KEY -R vigsK/vaidya_sahayak < ~/.ssh/vaidya-deploy
gh secret set DEPLOY_HOST -R vigsK/vaidya_sahayak --body "$IP"
HOSTKEY="$(ssh -i ~/.ssh/vaidya-server.key ubuntu@$IP 'cat /etc/ssh/ssh_host_ed25519_key.pub')" && \
gh secret set DEPLOY_KNOWN_HOSTS -R vigsK/vaidya_sahayak --body "$IP $HOSTKEY"
gh secret list -R vigsK/vaidya_sahayak
```

✅ **Check:** the list shows all three names.

Turn deploys on and start the first one:

```bash
gh variable set DEPLOY_ENABLED -R vigsK/vaidya_sahayak --body "true"
gh workflow run backend.yml -R vigsK/vaidya_sahayak --ref main
```

Open **Actions → Backend** on GitHub to watch it.

✅ **Check:** *test*, *build* and *deploy* all turn green, and `https://<server address>/health/ready` shows a long `version`
code instead of `unknown`.

Your Sarvam, LiveKit and database keys stay on the server. GitHub never needs them. To pause automatic deploys:

```bash
gh variable set DEPLOY_ENABLED -R vigsK/vaidya_sahayak --body "false"
```

To start again, run the two "turn deploys on" lines above once more, which also deploys what you pushed meanwhile.

---

## Later on

**Update the website.** Vercel does the rest after this. **Mac:**

```bash
cd ~/Desktop/vaidya_sahayak && git add -A && git commit -m "<what you changed>" && git push
```

**Update the server.** This ends any call in progress. With step 11 done, the same `git push` does it. Without it, **Mac:**

```bash
cd ~/Desktop/vaidya_sahayak && \
git archive HEAD | ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP> "rm -rf ~/app && mkdir ~/app && tar -x -C ~/app"
ssh -i ~/.ssh/vaidya-server.key ubuntu@<server IP>
```

**Server:**

```bash
cd ~/app
docker build -t ghcr.io/vigsk/vaidya-sahayak-api:latest .
cp deploy/docker-compose.yml /opt/vaidya-sahayak/
cd /opt/vaidya-sahayak
docker compose up -d
docker image prune -f
```

The last line removes the old version, which is large.

**Change a key or a limit.** **Server:** edit `/opt/vaidya-sahayak/.env` with `nano`, then:

```bash
cd /opt/vaidya-sahayak
docker compose up -d
```

**Stop new demos,** for example to save credit: set `DEMO_ENABLED=false` the same way.

**Keep an eye on** your Sarvam and LiveKit usage. Oracle may also take back a free server that is nearly idle for a week, so
open the website before an interview.

## If something goes wrong

| What you see | What to do |
|---|---|
| `Permission denied (publickey)` when logging in | Check the key's path, and that the user is `ubuntu`. |
| `permission denied` from Docker | Log out of the server and in again. |
| `db_unreachable` | Check the password in the connection string, and that Atlas allows the server's IP. |
| The server's address doesn't open | Check that `nslookup` shows the right IP and that ports 80 and 443 are open. Then look at Caddy's log, below. |
| The Vercel build stops with "must be set" | Add both variables from step 8, then redeploy. |
| The website opens, but the demo or sign-in fails | Check `BACKEND_URL`. After changing it, redeploy in Vercel. |
| Vercel cancels a redeploy because nothing changed | Push a small change to a file inside `web/`. |
| `git push` or `gh repo create` is refused because of a *workflow* permission | Run `gh auth refresh -s workflow`, then try again. |
| The *test* job fails in GitHub Actions | Open it to see which test failed. Nothing was deployed. |
| The *deploy* job fails | A missing secret is named in its log. If the server can't be reached, check `DEPLOY_HOST`. If the new version didn't start, the log says where its details are on the server. |
| Pages load but don't update by themselves | Check `NEXT_PUBLIC_WS_ORIGIN`: it starts with `wss://`. Redeploy after changing it. |
| Typing works but calls don't | Check the three LiveKit values and your LiveKit and Sarvam credit. Allow the microphone in the browser. |

**Server:** to see what the app and Caddy are saying:

```bash
cd /opt/vaidya-sahayak && docker compose logs --tail 50 api
cd /opt/edge && docker compose logs --tail 50 caddy
```

The logs can hold private details, so read them before you share them.
