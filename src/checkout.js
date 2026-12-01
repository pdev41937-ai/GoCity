let checkoutLoader;

function loadCheckout() {
  if (window.Razorpay) return Promise.resolve(window.Razorpay);
  checkoutLoader ||= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://checkout.razorpay.com/v1/checkout.js';
    script.async = true;
    script.onload = () => window.Razorpay ? resolve(window.Razorpay) : reject(new Error('Checkout is unavailable.'));
    script.onerror = () => reject(new Error('Checkout is unavailable.'));
    document.head.append(script);
  }).catch(error => {
    checkoutLoader = undefined;
    throw error;
  });
  return checkoutLoader;
}

export async function checkout(order, description) {
  if (order.status !== 'pending') return order.status;
  const Razorpay = await loadCheckout();
  return new Promise((resolve, reject) => {
    const form = new Razorpay({
      key: order.key_id,
      order_id: order.provider_order_id,
      amount: order.amount_paise,
      currency: 'INR',
      name: 'GoCity Cruiser',
      description,
      handler: () => resolve('verifying'),
      modal: { ondismiss: () => resolve('pending') },
    });
    form.on('payment.failed', () => reject(new Error('Payment did not go through. You can retry.')));
    form.open();
  });
}
