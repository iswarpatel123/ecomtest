# Task: Prove SureCart supports SetupIntent → multiple upsells → one final PaymentIntent

## Objective

Build and execute a real end-to-end integration test to determine whether SureCart can replace my custom e-commerce backend while my storefront remains on Cloudflare Pages/Workers.

My required payment flow is:

1. Create a SureCart customer.
2. Create a draft checkout containing a main product.
3. Create and confirm a Stripe SetupIntent for the customer without charging them.
4. Present two sequential upsell offers.
5. When an offer is accepted, add it as a regular line item to the same draft checkout. Do not charge for individual upsells.
6. After all offers are accepted or declined, finalize the checkout.
7. Confirm one final Stripe PaymentIntent for the combined amount.
8. Verify that SureCart has one paid order containing the main product and all accepted upsells.
9. Verify that Stripe has exactly one successful payment charge for the order.

The key acceptance criterion is **one successful charge for the final combined total, not a separate charge for each accepted upsell**.

Use test mode only. Never create a live charge.

## Working approach

Do not merely generate code or explain how I could test this. Build the smallest practical test harness, run it against my actual SureCart test environment and Stripe test account, inspect the resulting objects, and report the evidence.

Start by inspecting the current project directory. Reuse the existing project and package manager if appropriate. If there is no suitable project, create a small isolated test project.

Prefer Node.js/TypeScript for the API test harness and a minimal local browser page for Stripe.js confirmation.

Do not build a production storefront, migrate my catalog, or modify unrelated files. This is a disposable proof of concept.

Do not search the web. Use the endpoint inventory and constraints below. If an exact request schema or required operation is not specified, identify the missing information and ask me or stop at that checkpoint rather than inventing a payload.

## Safety and credential handling

All operations must use SureCart test mode and Stripe test credentials.

Ask me for credentials only when needed. Prefer prompting me to configure local environment variables rather than asking me to paste secrets into source code or logs.

Use a local `.env` file excluded from Git, and create a `.env.example` containing variable names only. Never print secrets, client secrets, full authorization headers, or secret API keys in logs or the final report.

Required configuration will likely include:

- `SURECART_API_KEY` — SureCart test-mode API key.
- `STRIPE_SECRET_KEY` — Stripe test secret key, for inspecting Stripe objects if necessary.
- `STRIPE_PUBLISHABLE_KEY` — Stripe test publishable key, for Stripe.js in the browser.
- `SURECART_MAIN_PRICE_ID` — existing test-mode main product price ID.
- `SURECART_UPSELL_1_PRICE_ID` — existing test-mode upsell 1 price ID.
- `SURECART_UPSELL_2_PRICE_ID` — existing test-mode upsell 2 price ID.

If SureCart requires a different test-mode credential or account configuration, pause and ask me.

Never send the SureCart API key or Stripe secret key to the browser. Only expose the Stripe publishable key and the specific client secret needed for the active test.

Do not use live-mode product/price IDs. Verify test/live mode on returned objects whenever possible. If test mode cannot be established confidently, stop before creating or finalizing any checkout.

## API base URLs

SureCart REST API:

`https://api.surecart.com/v1`

Authentication:

`Authorization: Bearer $SURECART_API_KEY`

Stripe API, for server-side verification only:

`https://api.stripe.com/v1`

Use the official Stripe SDK where practical instead of manually implementing Stripe API authentication.

## SureCart endpoints to use

Use these endpoints as the starting point:

### 1. Customers

- `POST /v1/customers` — create a test customer if one does not already exist.
- `GET /v1/customers` — list or inspect customers if needed.
- `GET /v1/customers/{id}` — retrieve a customer, if supported by the documented API.

Use a unique test email for each run. Store the returned SureCart customer ID.

Do not assume a Stripe Customer ID and SureCart customer ID are interchangeable.

### 2. Draft checkout

- `POST /v1/checkouts` — create a checkout.
- `GET /v1/checkouts/{id}` — retrieve the checkout.
- `PATCH /v1/checkouts/{id}` — update the draft checkout, including line items where supported.
- `PATCH /v1/checkouts/{id}/finalize` — finalize the checkout and obtain its associated PaymentIntent.

The checkout must contain the main product before the SetupIntent and upsell stages.

Verify the exact create/update request schemas from the API response or known endpoint definitions. Do not invent field names when they are unclear.

### 3. Line items

- `POST /v1/line_items` — add an ordinary line item using the checkout ID, price ID, and quantity, if this is the supported request schema.
- `POST /v1/line_items/upsell` — known endpoint, but **do not call it during the desired flow**. It is documented as attempting to pay for an upsell using the checkout's payment method.

For this test, accepted upsells must be added to the draft checkout as regular line items, not through the charge-on-accept upsell endpoint.

After each line-item operation, retrieve the checkout and inspect its items and totals. Verify that no payment or charge has been created.

### 4. SetupIntent / payment intents

- `POST /v1/payment_intents` — SureCart's API documentation shows this endpoint being used to create a Stripe SetupIntent with `type: "setup"` and a reusable payment method.

Determine the documented request schema and required customer fields. Create a SetupIntent for the same SureCart customer associated with the checkout.

Return only the required client-side details to the local browser harness. Confirm the SetupIntent using Stripe.js and a Stripe test payment method.

After confirmation, inspect the resulting SetupIntent and payment-method/customer association. Verify that it succeeded without creating a successful charge.

Do not assume that confirming a SetupIntent automatically makes its payment method usable by SureCart checkout finalization. This association is one of the central questions the experiment must answer.

### 5. Finalization

- `PATCH /v1/checkouts/{id}/finalize`

Finalize only once, after the upsell sequence is complete and the draft checkout contains all accepted products.

Inspect the full response structure, particularly the PaymentIntent and processor data. Determine whether finalization:

- Returns an unconfirmed PaymentIntent for client-side confirmation.
- Attempts payment automatically.
- Requires a payment-method identifier or another documented parameter.
- Fails because the SetupIntent's payment method is not associated with the checkout.

Do not retry finalization blindly. First inspect the checkout and payment state to determine whether a payment attempt or order creation already occurred.

If the endpoint returns a client secret, use the documented Stripe.js confirmation flow appropriate to the returned PaymentIntent state. Handle any required customer authentication.

Do not invent an undocumented way to associate the SetupIntent with the checkout. If the supported association sequence is unknown, stop and report the blocker.

### 6. Verify SureCart orders and charges

- `GET /v1/orders` — list orders, filtered by supported query parameters where available.
- `GET /v1/orders/{id}` — retrieve the resulting order.
- `GET /v1/charges` — inspect charge records. The API supports filters such as checkout IDs, customer IDs, and `live_mode`.
- `GET /v1/charges/{id}` — retrieve an individual charge if supported.

Use the actual endpoint schemas and response fields. Record the SureCart order ID, order status, checkout ID, line items, total, charge IDs, and associated PaymentIntent IDs.

Verify that all records belong to the test-mode customer and checkout created for this test.

## Stripe verification

Use the Stripe SDK with `STRIPE_SECRET_KEY` to inspect the relevant test-mode objects.

Inspect:

- The SetupIntent created before the upsell sequence.
- Its associated Stripe Customer and PaymentMethod.
- The final PaymentIntent.
- The resulting Charge objects.
- The final amount, currency, status, and payment-method association.

Distinguish a PaymentIntent from a Charge. A PaymentIntent is not itself proof that money was successfully charged.

For the core successful test, expect:

- One successful final PaymentIntent.
- One successful Charge for the final combined amount.
- No successful charge for either individual upsell.
- A single paid SureCart order containing the main product and both accepted upsells.

The SetupIntent must not create a charge.

If SureCart exposes its own charge records as well as Stripe's Charge objects, reconcile the two. Do not count the same underlying charge twice merely because it is represented in both systems.

## Test data

Use existing test-mode product prices if I provide them.

If I have not provided the price IDs, pause and ask me to supply them or help me locate them in the SureCart dashboard.

The intended test basket is:

- Main product: $20.00.
- Upsell 1: $5.00.
- Upsell 2: $5.00.

If these exact prices are unavailable, use the actual prices associated with my supplied IDs and calculate the expected total from those prices. Do not create or modify products without asking me first.

Assume USD for the test only if the products are configured in USD. Inspect the actual currency and report any discrepancy.

Use a Stripe test card that succeeds without additional authentication for the first baseline test. Use Stripe's documented test methods for any additional authentication or decline scenarios.

## Execution phases

Work through the phases in order. Pause when human input or account configuration is required.

### Phase A — Inspect and prepare

1. Inspect the project directory.
2. Create the minimal test harness.
3. Create `.env.example` and add `.env` to `.gitignore`.
4. Ask me for the SureCart test API key, Stripe test keys, and three price IDs, if not already configured locally.
5. Verify that the credentials work and the environment is in test mode.
6. If any endpoint schema is unknown, report the exact missing information and pause rather than guessing.

### Phase B — SetupIntent test

1. Create a unique SureCart test customer.
2. Create a draft checkout containing the main product.
3. Create a SetupIntent using SureCart's payment-intent endpoint.
4. Confirm it through Stripe.js in the local browser.
5. Verify the SetupIntent succeeded and the payment method is associated with the intended customer.
6. Inspect SureCart and Stripe for unexpected charges.
7. Report the results before continuing if the setup/payment-method association is unclear.

### Phase C — Add upsells without payment

1. Add upsell 1 through the ordinary line-item endpoint.
2. Retrieve the checkout and verify the line item and total.
3. Verify that no charge was created.
4. Add upsell 2 through the ordinary line-item endpoint.
5. Retrieve the checkout again and verify all three products and the final expected total.
6. Verify that no successful payment or charge was created during the upsell sequence.

If either regular line-item operation cannot update the draft checkout, stop and report the exact API response.

### Phase D — Final payment

1. Finalize the checkout exactly once.
2. Inspect the response and current checkout/payment state.
3. Follow the documented payment confirmation path.
4. Handle any required authentication.
5. If finalization automatically attempts payment, verify whether it uses the SetupIntent-created payment method and whether any extra charge has occurred.
6. Do not blindly repeat any request that might create a payment or order.

If finalization fails because the payment method cannot be associated with the checkout, capture the sanitized error response and stop. Do not work around it with the upsell endpoint or direct charges outside SureCart.

### Phase E — Reconcile results

Retrieve the SureCart order and charge records and inspect the corresponding Stripe objects.

Produce a report containing:

- SureCart customer ID.
- SureCart checkout ID.
- SureCart order ID and status.
- Main and upsell line items.
- Expected and actual final totals.
- SetupIntent ID and status.
- Final PaymentIntent ID and status.
- Stripe Charge IDs and statuses.
- Number of successful charges.
- Number of paid SureCart orders.
- Evidence that each upsell was added without a charge.
- Any discrepancy between SureCart and Stripe records.

Redact email addresses and all secrets from the report.

## Additional safety tests

Only after the baseline test passes, ask me whether to proceed with additional tests:

1. Decline both upsells and verify that only the main product is charged.
2. Accept one upsell and decline the other.
3. Simulate a declined final payment.
4. Simulate a payment requiring additional authentication.
5. Repeat an upsell request to test idempotency.
6. Repeat the finalize request safely after inspecting the resulting state.
7. Replay or simulate duplicate webhook delivery if a suitable test method is available.

Never create a second payment merely to test retry handling. Inspect state first.

## Constraints

- No live-mode payments.
- No direct Stripe charge outside the SureCart checkout flow.
- No use of `POST /v1/line_items/upsell` for the target flow.
- No hard-coded credentials.
- No secret credentials in browser code or logs.
- No fabricated endpoint schemas or undocumented request parameters.
- No blind retries for payment, line-item, or finalization requests.
- No production migration or unrelated refactoring.
- Do not claim success without inspecting the actual SureCart and Stripe records.

## Final deliverable

At the end, provide:

1. The minimal test harness and instructions to run it again.
2. A sanitized record of the exact endpoint sequence and HTTP statuses.
3. The observed SureCart and Stripe object IDs and statuses.
4. A table comparing expected versus actual charges, orders, line items, and totals.
5. A clear verdict:

   - **PASS:** One final successful charge, one paid order, all accepted items included.
   - **FAIL:** The required payment flow is not supported by the tested sequence.
   - **INCONCLUSIVE:** A missing API capability, schema, account configuration, or unsupported step prevented a valid test.

6. Any exact question that must be escalated to SureCart engineering.

Do not mark the test as passed just because the checkout API returns success. It passes only after the resulting payment and order records have been reconciled.

### Create test products automatically

Do not require me to create products or prices manually in the SureCart dashboard.

Use the documented SureCart API endpoints:

- `POST https://api.surecart.com/v1/products`
- `POST https://api.surecart.com/v1/prices`

Read the exact request schemas from the endpoint definitions available in the project or the API reference already provided. Do not guess required fields.

Create three clearly named test products:
- `E2E Test - Main Product` — $20 USD
- `E2E Test - Upsell 1` — $5 USD
- `E2E Test - Upsell 2` — $5 USD

Create the corresponding one-time prices, ensuring they are configured for the same test-mode environment used by the checkout and payment flow.

Before creating anything, verify how SureCart distinguishes test and live mode for product and price creation. If the correct mode cannot be established confidently, pause and ask me.

After creation, retrieve the records and verify the product IDs, price IDs, amounts, currency, and mode. Store the IDs in the local environment/configuration for reuse.

If product or price creation fails because of permissions, plan restrictions, or unsupported API behavior, show me the sanitized error and pause. Do not silently switch to live mode or create products manually without my approval.

### Human interaction and browser guidance

I am not familiar with Stripe, so guide me through every action that requires my participation.

- Before asking me to do anything, explain in plain English why the action is needed.
- When the local browser page is ready, explicitly pause and tell me the exact URL to open.
- Tell me which button to click and which Stripe test-card details to enter.
- Never ask me to enter real payment-card details.
- After I complete a browser step, wait for me to confirm completion before proceeding if the next step depends on my interaction.
- If a 3D Secure/authentication screen appears, explain what I should do and wait for confirmation.
- If an API request fails, show me the endpoint, HTTP status, and sanitized error, explain what it means, and ask for input when needed.
- Never claim a step succeeded until you have verified the resulting API or Stripe object.
- Keep track of completed steps and tell me what happens next.
- Do not ask me to inspect Stripe technical objects manually unless absolutely necessary; retrieve and inspect them through the API whenever possible.

Start by inspecting the project and preparing the test harness. Then ask for the credentials and any account setup you need. Do not attempt to finalize a checkout or create a charge until the setup and upsell steps are ready and you have explained what will happen.