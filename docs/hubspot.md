# Verify HG-009 against a HubSpot test account

The event log puts Drift Orchard at `customer` on sale version 5. An older version arrives later. The local query preserves version 5. To find out what the destination reports now, this optional command reads the lifecycle stage of one synthetic contact. It makes no writes.

## Set up a disposable test

1. In HubSpot, go to **Development → Testing → Test Accounts** and [create a developer test account](https://developers.hubspot.com/docs/getting-started/account-types). Open that account and note its numeric ID. The command rejects standard accounts and sandboxes.
2. Inside the test account, manually create a contact with the exact primary email `hg-009@example.invalid`. Set **Lifecycle stage** to **Lead**. Leave all messaging disabled. If the test portal rejects this reserved address, stop the test. Do not substitute a real contact.
3. In that same account, open **Development → Keys → Service keys**. Create a [service key](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/authentication/account-service-keys) with `crm.objects.contacts.read`. Do not grant CRM write access. HubSpot lists `oauth` for the [account details endpoint](https://developers.hubspot.com/docs/api-reference/legacy/account/account-information/get-account-details). If the credential cannot access that endpoint, use an authorized test-account bearer token with account metadata access and contact read access. The account check is mandatory.

## Run the check

From the repository root, replace the example ID with the developer test account ID.

```sh
python -m guard.hubspot --portal-id 12345678
```

Enter the credential at the hidden prompt. For automation, inject `HANDOFF_HUBSPOT_TOKEN` through a secret manager. Keep credentials out of command arguments, source files, screenshots and chat.

Run once with **Lead**, then manually advance the test contact to **Customer** and run again. The first stage disagrees with the expected customer state. The second agrees. Both runs use the same local event history. The CLI prints a comparison as JSON and leaves the local queue untouched. Revoke the key when finished.

## What the result establishes

- The first GET verifies that `accountType` equals `DEVELOPER_TEST` and that `portalId` matches the expected integer. Only then does a [second GET](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/contacts/get-contact) retrieve the fixed email with `idProperty=email` and request `email,lifecyclestage`. The connector verifies the primary address, requires an unarchived record and accepts only `lead`, `opportunity` or `customer`.
- This compares a present-day contact field with a synthetic expectation. It cannot establish which event changed the CRM, whether the CRM has a specific sale version or whether an email campaign is active. HubSpot [restricts backward lifecycle changes](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/contacts/guide) through its API.
- A missing record, unexpected response, permission failure or timeout makes verification unavailable. The command exits with an error and emits no verdict. It never follows redirects or retries automatically. For [rate limits](https://developers.hubspot.com/docs/developer-tooling/platform/usage-guidelines), wait for the applicable quota window before retrying.

Run `python -m unittest discover -s tests -p test_hubspot.py -v` to check the HTTP contract with mocked connections. These tests require no HubSpot account and cannot establish that a live credential has the necessary scopes.
