# Sign-in place from a local GeoLite2 City database

Human docs: docs/05_building_blocks/account_security/README.md
User guide: none — the guide names `$devices off` only; what a device line shows is not part of it

**Date:** 2026-12-14
**Status:** Built on `feat/signin-city`
**Spec:** `docs/10_rfcs/CABINET_DEVICE_SESSIONS_RFC.md` §7.5 (amended 2026-12-14).

## Decision

Each device session stores the city and country its sign-in came from, so two devices of one model can be told apart
in the devices list and the new-sign-in notice can say where it happened. The place is looked up on our own server, in
a local copy of MaxMind's free GeoLite2 City database:
- `MaxMindGeoAdapter` (`src/adapters/maxmind/`, `GeoLocatorPort`) reads the one stored object
  `geoip/GeoLite2-City.mmdb` from the media bucket into one in-process `maxminddb` reader, lazily, and reloads it at most
  once a day. It looks up the rightmost `X-Forwarded-For` entry (the address Google's front end appended), refuses any
  non-public address, and returns names in the user's UI language (English when the database has none). Should a
  load balancer or proxy ever sit in front of the service, that entry would be the proxy's address and the place the
  proxy's location: wrong, but still not forgeable by the client.
- `DeviceSessionService.start` waits for it at most 5 s; an unknown address, a missing database or any error leaves the
  place unknown and never fails a sign-in.
- The weekly `geoip_refresh` worker task downloads the newest database with the account's licence key and overwrites
  that one object.
- The new-sign-in notice goes to a device the user does not know: the device's latest earlier session decides, and it
  keeps the device known while live, or after a logout, supersede or idle end that came after the user's latest revoke
  out of distrust (a devices-list removal, the kill switch, a replay, the account lock; `device_known_to_user`).

## Alternatives rejected

- **Cloudflare's visitor-location headers.** The service domain is DNS-only at Cloudflare, not proxied: Cloud Run's
  managed certificates break behind the proxy, so no request carries the headers. Proxying the domain to get them would
  trade the certificate setup for a location field.
- **A third-party IP lookup API.** Every sign-in would send the user's address to another company, the one thing this
  feature must not do; it would also add a network call, a quota and a failure mode to every sign-in.
- **No place at all.** Line 2 then cannot tell two "MacBook Air 13″ · Chrome" entries apart except by dates.

## The licence duties (GeoLite End User License Agreement) and how each is met

| Duty | How it is met |
|---|---|
| Use the latest release; update promptly | The weekly job fetches the newest database (MaxMind publishes twice a week); every instance reloads the stored copy at most a day after it changes. |
| Destroy old copies within 30 days | One object is overwritten, never versioned (the bucket has no versioning); the replaced generation lives only in the bucket's 7-day soft delete; the bucket's 30-day age rule deletes the object if refreshes stop; an instance drops its in-memory copy at the next daily reload. The download is never written to disk. |
| Attribution | "This product includes GeoLite Data created by MaxMind, available from https://www.maxmind.com" under the Cabinet's device list, in all four languages, and in this record. |
| No identifying or locating a specific person or household | Only the city and the country are stored and shown; the coordinates, postal code and subdivisions in the record are dropped (`sign_in_place.place_from_record`). |
| No reselling or redistributing the data | The database never leaves our bucket and instances; the repository holds no copy (the tests build a tiny database of invented places with `mmdb-writer`). |
| Keep the licence key private | `MAXMIND_ACCOUNT_ID` and `MAXMIND_LICENSE_KEY` live in Secret Manager, mounted on the main service only, never logged and never part of an error's text. |

## Privacy

The address is used once, at sign-in, and is stored nowhere and logged nowhere (an error log names only the exception's
type). A person sees only their own sessions' places. The stored names are cleaned of control characters and markup and
capped, and both surfaces escape them.

## Costs

The database is about 50 MB; the reader keeps the downloaded bytes as its one buffer, so an instance holds about 50 MB,
and about 100 MB for the moment a daily reload holds the old and the new copy, against the main service's 2 GiB. A
lookup takes about 0.13 ms. One download a week of the account's 30 a day.
