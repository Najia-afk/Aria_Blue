# Security

## Report a problem

Please do **not** open a public issue for a security problem. Use GitHub's private form: on the page of this repository, open **Security**, then **Report a vulnerability**. Only the maintainer sees it.

Tell us what you did, what happened, and which version you use. Leave out real keys and private chats. One person maintains Aria in their free time, so there is no promised answer time and no reward. You get an honest answer, and credit if you want it.

Fixes are made for the newest version only.

## What you should know before you run her

**The dashboard has no login.** Whoever can open it can read the chats and give her work. By default it answers on your own computer only. Never make it reachable from the internet. For your own phone, use a private network such as Tailscale: [how](docs/operations/quickstart.md#open-her-on-your-phone). The [editor access](docs/operations/editor.md) has a key of its own (`ARIA_EDITOR_KEY`), is off by default and refuses web pages. Without that key it is as open as the dashboard. The Settings page shows no key and cannot touch the running containers: a change counts only after a command on the computer itself.

**One owner, one machine.** Aria is made for one person who trusts everybody in the same private network. She is not made for several users who must not see each other's data.

**She reads text from strangers.** Web pages and posts can hold hidden orders for a language model. Guards check what comes in and what goes out, and signed requests say which agent asks. They lower the risk. They do not remove it. Do not give her a key whose misuse you could not accept.

**Your words leave the machine.** Language models run at a provider. What goes where: [README](README.md#what-it-needs-what-it-costs-where-your-data-goes).

**Code runs in a sandbox** without a way to the database or the keys. It can reach public addresses on the internet. A container is a wall, not a vault.

**One service holds a strong right.** `docker-socket-proxy` can list, stop and restart containers. Only the API can reach it, and the service buttons that use it are off by default.

**A model server on a Mac** (port 8080) listens on all network addresses and has no password. Use the firewall.

**Your settings file**, `stacks/brain/.env`, holds every secret. Never send it to anybody, and never put it into git.
