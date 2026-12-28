# Demo deploy on Vercel Hobby

A free public demo of the meter service. It is **not** a factory release: it has no staging, no release owner and no production approval. The release path stays `60-release.yml`.

Vercel builds [app/Dockerfile.vercel](../app/Dockerfile.vercel) with its [Container Runtime](https://vercel.com/docs/functions/runtimes/container) (beta, all plans). `app/Dockerfile` is not used: the release workflow feeds it a jar it has already built.

## Manual steps (maintainer)

1. Create a Vercel Hobby account and import the GitHub repository as a new project.
2. Set **Root Directory** to `app`. The framework preset should read **Container**.
3. Add the environment variable `PORT` = `8080`. Vercel sends traffic to port 80 unless `PORT` says otherwise, and the container runs as a non-root user.
4. Check that the production branch is `master`, then deploy.
5. Under **Firewall**, add the one rate limiting rule Hobby allows: all paths, by IP, 100 requests per 60 seconds, action 429.
6. Test it:

```bash
curl -fsS https://<project>.vercel.app/actuator/health
curl -fsS https://<project>.vercel.app/meters
curl -fsS https://<project>.vercel.app/overview.html
```

[app/vercel.json](../app/vercel.json) limits Git deploys to `master`, so factory and agent branches are not built.

## Caveats

- **Non-commercial only.** The [Vercel terms](https://vercel.com/legal/terms) restrict Hobby to personal or non-commercial use. Vercel can pause a Hobby team that exceeds the included usage.
- **Data is lost.** Meters and readings live in memory. An instance stops after 5 minutes without traffic in production (30 seconds in preview), and every deploy starts empty.
- **More than one instance means more than one data set.** Under load Vercel can start several instances that share nothing: a reading can return 404 for a meter that was just registered.
- **A Git-connected deploy bypasses the production approval.** Every merge to `master` goes live on Vercel without the release owner.
- **Cold starts.** The first request after a stop waits for the JVM and Spring to start.
- **The beta can change.** Check the Vercel docs if a build stops working.

## Is the public API safe to expose?

Only as a throwaway demo with made-up data. There is no authentication.

| Risk | State |
| --- | --- |
| Anyone can read, change and remove all data | Open |
| Request rate | No limit in the app; only the firewall rule of step 5 |
| Input values | Bounded: `kwh` at most 12 integer digits and 30 decimal places, `id` and `meterId` at most 64 characters, `takenAt` years 0000 to 9999 |
| Stored readings | Capped at 10000 readings (`meter.limits.max-readings`); a new one beyond that gets 507 |
| The number of meters is not capped | Open: abuse can exhaust memory and crash the instance |

The worst outcome is a crashed or emptied instance: there are no secrets and no database behind it, but abuse does count against the Hobby usage allowance. Do not put real meter data in it. Anyone can also fill the reading store, so that new readings are refused. If the demo must stay up unattended, add authentication and a meter cap first.
