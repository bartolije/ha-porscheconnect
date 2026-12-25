# Troubleshooting

[← Back to the README](../README.md)

What to do when something does not work, and what the integration cannot do.


## Troubleshooting

<details>
<summary>"Invalid authentication" when signing in</summary>

**What you see.** The form comes back with *Invalid authentication*.

**Why.** Porsche refused the email or the password, or the account uses
two-factor authentication, which cannot sign in from Home Assistant.

**What to do.** Check that the same email and password work in the My Porsche
app, then try again.

</details>

<details>
<summary>"Failed to connect" or "Unexpected error" when signing in</summary>

**What you see.** The form comes back with *Failed to connect* or *Unexpected
error*.

**Why.** Porsche did not answer, or answered something the integration does not
understand. Porsche also limits the number of sign-ins.

**What to do.** Wait a few minutes and try again. If it lasts, open an issue
with the log: *Unexpected error* writes the details there.

</details>

<details>
<summary>A captcha is asked, again and again</summary>

**What you see.** A picture to copy when signing in, sometimes several times.

**Why.** Porsche asks for it after several sign-ins, and each picture can be
used once.

**What to do.** Copy the characters and submit. If the form comes back, enter
your password again: a new picture follows.

</details>

<details>
<summary>The car is there but most entities are missing</summary>

**What you see.** The device exists with only a few entities.

**Why.** The car is not paired in its PCM, or its Porsche Connect contract is
not active. In the second case Home Assistant says so under **Settings →
Repairs**.

**What to do.** Pair the car with the code shown in the My Porsche app, or
renew the contract. For a pairing, reload the integration afterwards; after a
renewal, the entities come back by themselves.

</details>

<details>
<summary>A car is missing, or disappeared</summary>

**What you see.** A car of yours has no device, or its device is gone.

**Why.** The model has no Porsche Connect, or the car is no longer on your My
Porsche account. A car that left the account is removed within 12 hours. The
last car of an account is not removed by itself: delete its device by hand.

**What to do.** Check the car in the My Porsche app. Once it is on the account
again, it comes back at the next update.

</details>

<details>
<summary>Home Assistant asks me to sign in again</summary>

**What you see.** A notification asking for the password of the account.

**Why.** Porsche ended the session, or the password changed.

**What to do.** Enter your password, and the captcha if one is shown.

</details>

<details>
<summary>The integration does not start: access blocked</summary>

**What you see.** The entry is in error with *Porsche has blocked access for
this account*.

**Why.** The account is locked, or mobile access is disabled for it.

**What to do.** Sign in to the My Porsche app to lift it, then reload the
integration.

</details>

<details>
<summary>Lock works, unlock does not</summary>

**What you see.** Unlocking fails, or says the PIN is missing or invalid.

**Why.** Unlocking needs the 4-digit security PIN of the Porsche app.

**What to do.** Set it as the *default code* in the options of the lock entity.

</details>

### Reporting a problem

Download the diagnostics from the device page (⋮ → Download diagnostics): your
email, password, position and the name of your car are removed, and the VIN is
masked. For more detail, enable debug logs:

```yaml
logger:
  logs:
    custom_components.myporscheconnect: debug
    pymyporscheconnect: debug
```

The log never holds your password, a token or your PIN. It does name your VIN:
remove it before posting.

## Known limitations

- An active Porsche Connect subscription is required, and the car must be paired
  in its PCM.
- Porsche Car Connect, the older service, is not supported.
- Porsche accounts with two-factor authentication cannot sign in.
- Data is at most 32 minutes old: Porsche sends nothing by itself.
- On some model years, Porsche does not keep a charge target set from outside
  its own app.
- A captcha may be asked at sign-in, more often after several attempts.
- An entity appears once the car reports what it shows. While the car sends
  nothing (privacy mode, communication interrupted), doors, tire pressure and
  dashboard alerts are unknown.
