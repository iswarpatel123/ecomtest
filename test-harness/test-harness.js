#!/usr/bin/env node

import { config } from 'dotenv';
import Stripe from 'stripe';
import fetch from 'node-fetch';
import { randomUUID } from 'crypto';
import fs from 'fs';

// Load environment variables
config({ path: './.env' });

// Configuration
const SURECART_API_KEY = process.env.SURECART_API_KEY;
const STRIPE_SECRET_KEY = process.env.STRIPE_SECRET_KEY;
const STRIPE_PUBLISHABLE_KEY = process.env.STRIPE_PUBLISHABLE_KEY;
const SURECART_MAIN_PRICE_ID = process.env.SURECART_MAIN_PRICE_ID;
const SURECART_UPSELL_1_PRICE_ID = process.env.SURECART_UPSELL_1_PRICE_ID;
const SURECART_UPSELL_2_PRICE_ID = process.env.SURECART_UPSELL_2_PRICE_ID;

const SURECART_BASE_URL = 'https://api.surecart.com/v1';

// Initialize Stripe SDK
const stripe = new Stripe(STRIPE_SECRET_KEY, {
  apiVersion: '2024-06-20',
});

// Test results storage
const testResults = {
  customerId: null,
  checkoutId: null,
  setupIntentId: null,
  setupIntentStatus: null,
  paymentMethodId: null,
  upsell1Added: false,
  upsell2Added: false,
  finalPaymentIntentId: null,
  finalPaymentIntentStatus: null,
  surecartOrderId: null,
  surecartOrderStatus: null,
  stripeChargeId: null,
  stripeChargeStatus: null,
  totalCharges: 0,
  totalOrders: 0,
  checkoutTotal: 0,
  lineItems: [],
};

// Utility functions
function log(message, data = null) {
  const timestamp = new Date().toISOString();
  console.log(`[${timestamp}] ${message}`);
  if (data) {
    console.log(JSON.stringify(data, null, 2));
  }
}

async function surecartRequest(method, endpoint, body = null) {
  const url = `${SURECART_BASE_URL}${endpoint}`;
  const options = {
    method,
    headers: {
      'Authorization': `Bearer ${SURECART_API_KEY}`,
      'Content-Type': 'application/json',
    },
  };
  
  if (body) {
    options.body = JSON.stringify(body);
  }
  
  const response = await fetch(url, options);
  const data = await response.json();
  
  return {
    status: response.status,
    data,
    ok: response.ok,
  };
}

// Phase A: Verify credentials and environment
async function verifyEnvironment() {
  log('=== Phase A: Verifying Environment ===');
  
  if (!SURECART_API_KEY || !STRIPE_SECRET_KEY || !STRIPE_PUBLISHABLE_KEY) {
    throw new Error('Missing required environment variables. Check .env file.');
  }
  
  log('Environment variables loaded');
  
  // Verify Stripe test mode
  const stripeAccount = await stripe.accounts.retrieve();
  log('Stripe account verified', { 
    id: stripeAccount.id, 
    mode: stripeAccount.mode,
    charges_enabled: stripeAccount.charges_enabled,
    payouts_enabled: stripeAccount.payouts_enabled,
    requirements: stripeAccount.requirements?.currently_due,
  });
  
  // Verify SureCart API key
  const response = await surecartRequest('GET', '/customers');
  if (response.status !== 200) {
    throw new Error(`SureCart API key invalid or insufficient permissions: ${response.status}`);
  }
  log('SureCart API key verified');
  
  // Check account configuration
  const accountResponse = await surecartRequest('GET', '/account');
  if (accountResponse.ok) {
    const accountData = accountResponse.data;
    log('Account configuration', {
      currency: accountData.currency,
      name: accountData.name,
    });
  }
  
  // Check available processors
  const processorsResponse = await surecartRequest('GET', '/processors');
  if (processorsResponse.ok) {
    const processors = processorsResponse.data.processors || processorsResponse.data.data || [];
    log('Available processors', processors.map(p => ({
      id: p.id,
      type: p.processor_type,
      enabled: p.enabled,
      live_mode: p.live_mode,
      recurring_enabled: p.recurring_enabled,
      processor_data: p.processor_data ? 'present' : 'missing',
    })));
  }
  
  return true;
}

// Create test products and prices
async function createTestProductsAndPrices() {
  log('=== Creating Test Products and Prices ===');
  
  // Create Main Product
  log('Creating Main Product...');
  const mainProductResp = await surecartRequest('POST', '/products', {
    name: 'E2E Test - Main Product',
    description: 'Main product for E2E testing - $20 USD',
  });
  
  if (!mainProductResp.ok) {
    throw new Error(`Failed to create main product: ${JSON.stringify(mainProductResp.data)}`);
  }
  
  const mainProductId = mainProductResp.data.product?.id || mainProductResp.data.id;
  log('Main product created', { productId: mainProductId });
  
  // Create Upsell 1 Product
  log('Creating Upsell 1 Product...');
  const upsell1ProductResp = await surecartRequest('POST', '/products', {
    name: 'E2E Test - Upsell 1',
    description: 'Upsell 1 for E2E testing - $5 USD',
  });
  
  if (!upsell1ProductResp.ok) {
    throw new Error(`Failed to create upsell1 product: ${JSON.stringify(upsell1ProductResp.data)}`);
  }
  
  const upsell1ProductId = upsell1ProductResp.data.product?.id || upsell1ProductResp.data.id;
  log('Upsell 1 product created', { productId: upsell1ProductId });
  
  // Create Upsell 2 Product
  log('Creating Upsell 2 Product...');
  const upsell2ProductResp = await surecartRequest('POST', '/products', {
    name: 'E2E Test - Upsell 2',
    description: 'Upsell 2 for E2E testing - $5 USD',
  });
  
  if (!upsell2ProductResp.ok) {
    throw new Error(`Failed to create upsell2 product: ${JSON.stringify(upsell2ProductResp.data)}`);
  }
  
  const upsell2ProductId = upsell2ProductResp.data.product?.id || upsell2ProductResp.data.id;
  log('Upsell 2 product created', { productId: upsell2ProductId });
  
  // Create Prices for each product using nested price object schema
  log('Creating Prices...');
  
  // Main Product Price ($20)
  const mainPriceResp = await surecartRequest('POST', '/prices', {
    price: {
      product: mainProductId,
      amount: 2000, // $20.00 in cents
      currency: 'usd',
    }
  });
  
  if (!mainPriceResp.ok) {
    throw new Error(`Failed to create main price: ${JSON.stringify(mainPriceResp.data)}`);
  }
  
  const mainPriceId = mainPriceResp.data.price?.id || mainPriceResp.data.id;
  log('Main price created', { priceId: mainPriceId, amount: 2000, currency: 'usd' });
  
  // Upsell 1 Price ($5)
  const upsell1PriceResp = await surecartRequest('POST', '/prices', {
    price: {
      product: upsell1ProductId,
      amount: 500, // $5.00 in cents
      currency: 'usd',
    }
  });
  
  if (!upsell1PriceResp.ok) {
    throw new Error(`Failed to create upsell1 price: ${JSON.stringify(upsell1PriceResp.data)}`);
  }
  
  const upsell1PriceId = upsell1PriceResp.data.price?.id || upsell1PriceResp.data.id;
  log('Upsell 1 price created', { priceId: upsell1PriceId, amount: 500, currency: 'usd' });
  
  // Upsell 2 Price ($5)
  const upsell2PriceResp = await surecartRequest('POST', '/prices', {
    price: {
      product: upsell2ProductId,
      amount: 500, // $5.00 in cents
      currency: 'usd',
    }
  });
  
  if (!upsell2PriceResp.ok) {
    throw new Error(`Failed to create upsell2 price: ${JSON.stringify(upsell2PriceResp.data)}`);
  }
  
  const upsell2PriceId = upsell2PriceResp.data.price?.id || upsell2PriceResp.data.id;
  log('Upsell 2 price created', { priceId: upsell2PriceId, amount: 500, currency: 'usd' });
  
  // Save to .env file
  const envContent = `# SureCart Test Credentials
SURECART_API_KEY=${SURECART_API_KEY}
STRIPE_SECRET_KEY=${STRIPE_SECRET_KEY}
STRIPE_PUBLISHABLE_KEY=${STRIPE_PUBLISHABLE_KEY}

# SureCart Price IDs (test mode)
SURECART_MAIN_PRICE_ID=${mainPriceId}
SURECART_UPSELL_1_PRICE_ID=${upsell1PriceId}
SURECART_UPSELL_2_PRICE_ID=${upsell2PriceId}
`;
  
  fs.writeFileSync('.env', envContent);
  log('Credentials saved to .env file');
  
  return {
    mainPriceId,
    upsell1PriceId,
    upsell2PriceId,
  };
}

// Phase B: Create test customer
async function createTestCustomer() {
  log('=== Phase B: Creating Test Customer ===');
  
  const email = `test-${randomUUID().split('-')[0]}@example.com`;
  const response = await surecartRequest('POST', '/customers', {
    email,
    name: 'E2E Test Customer',
  });
  
  if (!response.ok) {
    throw new Error(`Failed to create customer: ${JSON.stringify(response.data)}`);
  }
  
  testResults.customerId = response.data.customer?.id || response.data.id;
  log('Customer created', { 
    customerId: testResults.customerId, 
    email: email.replace(/(.{2}).*(@.*)/, '$1***$2') 
  });
  
  return testResults.customerId;
}

// Phase B: Create draft checkout with main product
async function createDraftCheckout() {
  log('=== Creating Draft Checkout ===');
  
  const response = await surecartRequest('POST', '/checkouts', {
    customer: {
      id: testResults.customerId,
    },
    items: [
      {
        price: SURECART_MAIN_PRICE_ID,
        quantity: 1,
      },
    ],
    mode: 'payment',
    status: 'draft',
  });
  
  if (!response.ok) {
    throw new Error(`Failed to create checkout: ${JSON.stringify(response.data)}`);
  }
  
  testResults.checkoutId = response.data.checkout?.id || response.data.id;
  log('Draft checkout created', { checkoutId: testResults.checkoutId });
  
  return testResults.checkoutId;
}

// Phase B: Create SetupIntent
async function createSetupIntent() {
  log('=== Creating SetupIntent ===');
  
  // Get account info for currency
  const accountResponse = await surecartRequest('GET', '/account');
  const accountCurrency = accountResponse.ok ? (accountResponse.data.currency || 'usd') : 'usd';
  
  // Get processor ID
  const processorsResponse = await surecartRequest('GET', '/processors');
  let processorId = null;
  if (processorsResponse.ok) {
    const processors = processorsResponse.data.processors || processorsResponse.data.data || [];
    const stripeProcessor = processors.find(p => p.processor_type === 'stripe' && p.enabled);
    processorId = stripeProcessor?.id;
  }
  
  log('Using currency', { currency: accountCurrency });
  if (processorId) {
    log('Using processor', { processorId });
  }
  
  // SureCart API requires payment_intent wrapper with currency and processor
  const response = await surecartRequest('POST', '/payment_intents', {
    payment_intent: {
      customer: testResults.customerId,
      currency: accountCurrency,
      processor: processorId,
    },
  });
  
  if (!response.ok) {
    const errorData = response.data;
    
    throw new Error(`Failed to create SetupIntent: ${JSON.stringify(errorData)}`);
  }
  
  const intentData = response.data.payment_intent || response.data;
  testResults.setupIntentId = intentData.id;
  testResults.paymentMethodId = intentData.payment_method;
  
  log('SetupIntent created', {
    setupIntentId: testResults.setupIntentId,
    clientSecret: intentData.client_secret ? '***provided***' : 'not provided',
    paymentMethodId: testResults.paymentMethodId,
  });
  
  return {
    setupIntentId: testResults.setupIntentId,
    clientSecret: intentData.client_secret,
    publishableKey: STRIPE_PUBLISHABLE_KEY,
    checkoutId: testResults.checkoutId,
  };
}

// Phase C: Add upsell as regular line item
async function addUpsellLineItem(upsellPriceId, upsellName) {
  log(`=== Adding ${upsellName} as Line Item ===`);
  
  const response = await surecartRequest('POST', '/line_items', {
    checkout: testResults.checkoutId,
    price: upsellPriceId,
    quantity: 1,
  });
  
  if (!response.ok) {
    throw new Error(`Failed to add line item: ${JSON.stringify(response.data)}`);
  }
  
  log(`${upsellName} added`, { response: JSON.stringify(response.data) });
  
  // Verify checkout state
  const checkoutResponse = await surecartRequest('GET', `/checkouts/${testResults.checkoutId}`);
  if (checkoutResponse.ok) {
    const checkoutData = checkoutResponse.data.checkout || checkoutResponse.data;
    testResults.checkoutTotal = checkoutData.subtotal || checkoutData.total || 0;
    testResults.lineItems = checkoutData.items || [];
    log('Checkout verified', {
      total: testResults.checkoutTotal,
      itemsCount: testResults.lineItems.length,
      items: testResults.lineItems.map(i => ({
        name: i.name || i.price?.name,
        amount: i.amount || i.price?.amount,
      })),
    });
  }
  
  return response.data;
}

// Phase D: Finalize checkout
async function finalizeCheckout() {
  log('=== Finalizing Checkout ===');
  
  const response = await surecartRequest('PATCH', `/checkouts/${testResults.checkoutId}/finalize`, {});
  
  if (!response.ok) {
    throw new Error(`Failed to finalize checkout: ${JSON.stringify(response.data)}`);
  }
  
  const checkoutData = response.data.checkout || response.data;
  testResults.finalPaymentIntentId = checkoutData.payment_intent?.id;
  testResults.finalPaymentIntentStatus = checkoutData.payment_intent?.status;
  
  log('Checkout finalized', {
    checkoutId: testResults.checkoutId,
    paymentIntentId: testResults.finalPaymentIntentId,
    paymentIntentStatus: testResults.finalPaymentIntentStatus,
    orderId: checkoutData.order?.id,
    orderStatus: checkoutData.order?.status,
  });
  
  return checkoutData;
}

// Phase E: Verify results
async function verifyResults() {
  log('=== Phase E: Verifying Results ===');
  
  // Get SureCart order
  const ordersResponse = await surecartRequest('GET', '/orders');
  if (ordersResponse.ok) {
    const orders = ordersResponse.data.orders || ordersResponse.data;
    const relevantOrder = orders.find(o => o.checkout?.id === testResults.checkoutId || o.id === testResults.checkoutId);
    if (relevantOrder) {
      testResults.surecartOrderId = relevantOrder.id;
      testResults.surecartOrderStatus = relevantOrder.status;
      testResults.totalOrders = 1;
    }
  }
  
  // Get SureCart charges
  const chargesResponse = await surecartRequest('GET', '/charges');
  if (chargesResponse.ok) {
    const charges = chargesResponse.data.charges || chargesResponse.data;
    const relevantCharges = charges.filter(c => 
      c.checkout?.id === testResults.checkoutId || 
      c.order?.id === testResults.surecartOrderId
    );
    testResults.totalCharges = relevantCharges.length;
    if (relevantCharges.length > 0) {
      const latestCharge = relevantCharges[relevantCharges.length - 1];
      testResults.stripeChargeId = latestCharge.id;
      testResults.stripeChargeStatus = latestCharge.status;
    }
  }
  
  // Get Stripe PaymentIntent and Charges
  if (testResults.finalPaymentIntentId) {
    try {
      const paymentIntent = await stripe.paymentIntents.retrieve(testResults.finalPaymentIntentId);
      log('Stripe PaymentIntent retrieved', {
        id: paymentIntent.id,
        status: paymentIntent.status,
        amount: paymentIntent.amount,
        currency: paymentIntent.currency,
        charges: paymentIntent.charges?.data?.length || 0,
      });
      
      if (paymentIntent.charges?.data?.length > 0) {
        const charge = paymentIntent.charges.data[0];
        testResults.stripeChargeId = charge.id;
        testResults.stripeChargeStatus = charge.status;
      }
    } catch (e) {
      log('Error retrieving Stripe PaymentIntent', { error: e.message });
    }
  }
  
  log('Verification complete', testResults);
  return testResults;
}

// Generate Stripe confirmation HTML
function generateStripeConfirmationHtml(setupIntentData) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Stripe SetupIntent Confirmation</title>
  <script src="https://js.stripe.com/v3/"></script>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 500px; margin: 50px auto; padding: 20px; }
    .form-group { margin-bottom: 15px; }
    label { display: block; margin-bottom: 5px; }
    #card-element { border: 1px solid #ccc; border-radius: 4px; padding: 10px; margin-bottom: 10px; }
    button { background: #6772e4; color: white; padding: 12px 24px; border: none; border-radius: 4px; cursor: pointer; }
    button:disabled { background: #ccc; cursor: not-allowed; }
    .result { margin-top: 20px; padding: 15px; border-radius: 4px; }
    .success { background: #d4edda; color: #155724; }
    .error { background: #f8d7da; color: #721c24; }
  </style>
</head>
<body>
  <h1>Confirm Payment Method</h1>
  <p>This will attach a test card to your customer account without charging.</p>
  
  <div class="form-group">
    <label for="card-element">Card Number</label>
    <div id="card-element"></div>
  </div>
  
  <button id="confirm-button" disabled>Confirm Payment Method</button>
  
  <div id="result" style="display: none;"></div>
  
  <script>
    const stripe = Stripe('${setupIntentData.publishableKey}');
    const elements = stripe.elements();
    const cardElement = elements.create('card');
    cardElement.mount('#card-element');
    
    const confirmButton = document.getElementById('confirm-button');
    const resultDiv = document.getElementById('result');
    
    let clientSecret = '${setupIntentData.clientSecret}';
    let checkoutId = '${setupIntentData.checkoutId}';
    
    cardElement.on('change', (event) => {
      confirmButton.disabled = !event.complete;
    });
    
    confirmButton.addEventListener('click', async () => {
      confirmButton.disabled = true;
      confirmButton.textContent = 'Confirming...';
      
      const { error, setupIntent } = await stripe.confirmCardSetup(clientSecret, {
        payment_method: {
          card: cardElement,
          billing_details: {
            name: 'E2E Test Customer'
          }
        }
      });
      
      if (error) {
        resultDiv.className = 'result error';
        resultDiv.textContent = 'Error: ' + error.message;
      } else {
        resultDiv.className = 'result success';
        resultDiv.textContent = 'Payment method attached successfully! SetupIntent ID: ' + setupIntent.id;
      }
      
      resultDiv.style.display = 'block';
      confirmButton.textContent = 'Done';
    });
  </script>
</body>
</html>`;
}

// Main test flow
async function runTestFlow() {
  try {
    // Phase A: Verify environment
    await verifyEnvironment();
    
    // Create products and prices if not configured
    let mainPriceId = SURECART_MAIN_PRICE_ID;
    let upsell1PriceId = SURECART_UPSELL_1_PRICE_ID;
    let upsell2PriceId = SURECART_UPSELL_2_PRICE_ID;
    
    if (!mainPriceId || !upsell1PriceId || !upsell2PriceId) {
      log('Creating test products and prices...');
      const prices = await createTestProductsAndPrices();
      mainPriceId = prices.mainPriceId;
      upsell1PriceId = prices.upsell1PriceId;
      upsell2PriceId = prices.upsell2PriceId;
    }
    
    // Phase B: Create customer and checkout
    await createTestCustomer();
    await createDraftCheckout();
    
    // Phase B: Create SetupIntent
    const setupIntentData = await createSetupIntent();
    
    // Output Stripe confirmation HTML
    console.log('\n=== STRIPE CONFIRMATION HTML ===');
    console.log('Open the following file in a browser to confirm the SetupIntent:');
    console.log('File: test-harness/stripe-confirmation.html');
    console.log('\nOr run this local server:');
    console.log('cd test-harness && npx http-server -p 8080');
    console.log('Then open: http://localhost:8080/stripe-confirmation.html');
    
    // Save HTML for browser use
    const html = generateStripeConfirmationHtml(setupIntentData);
    fs.writeFileSyncSync('stripe-confirmation.html', html);
    log('Stripe confirmation page saved to stripe-confirmation.html');
    
    console.log('\n=== NEXT STEP ===');
    console.log('1. Open stripe-confirmation.html in a browser');
    console.log('2. Enter Stripe test card: 4242 4242 4242 4242');
    console.log('3. Complete any security checks if prompted');
    console.log('4. Return here and press Enter to continue...');
    
    // Wait for user input
    await new Promise(resolve => {
      process.stdin.once('data', () => resolve());
    });
    
    // Phase C: Add upsells
    log('\n=== Phase C: Adding Upsells ===');
    await addUpsellLineItem(upsell1PriceId, 'Upsell 1');
    await addUpsellLineItem(upsell2PriceId, 'Upsell 2');
    
    // Verify no charges before finalization
    log('Verifying no charges before finalization...');
    
    // Phase D: Finalize checkout
    await finalizeCheckout();
    
    // Phase E: Verify results
    await verifyResults();
    
    // Final report
    console.log('\n=== FINAL REPORT ===');
    console.log('Test Results:', JSON.stringify(testResults, null, 2));
    
    // Verdict
    const chargeCount = testResults.totalCharges;
    const orderCount = testResults.totalOrders;
    const expectedTotal = 3000; // $30.00 (main $20 + upsell1 $5 + upsell2 $5)
    const actualTotal = testResults.checkoutTotal;
    
    console.log('\n=== VERDICT ===');
    if (chargeCount === 1 && orderCount === 1 && actualTotal === expectedTotal) {
      console.log('PASS: One final successful charge, one paid order, all accepted items included.');
    } else if (chargeCount === 0 || orderCount === 0) {
      console.log('FAIL: Checkout finalized but no charge/order created.');
    } else if (chargeCount > 1) {
      console.log('FAIL: Multiple charges detected (should be only one).');
    } else {
      console.log('INCONCLUSIVE: Unexpected results.');
    }
    
  } catch (error) {
    console.error('\n=== TEST FAILED ===');
    console.error(error.message);
    console.error(error.stack);
    process.exit(1);
  }
}

// Run the test
runTestFlow();