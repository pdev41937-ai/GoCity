export const brandLogo = '/assets/gocity-cruiser-logo.png';
export const paperPlaneLogo = '/assets/gocity-logo-cropped.png';
export const cityPhoto = '/assets/gocity-city.webp';
export const cityCenter = [72.5714, 23.0225];
export const money = value => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(value);
export const titleCase = value => value?.replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase());
export const rideVehicles = [
  ['Bike Taxi', '1 passenger', 'bike-taxi'],
  ['Auto Rickshaw', '3 passengers', 'auto-rickshaw'],
  ['Mini Car', '4 passengers', 'mini-car'],
  ['Sedan', '4 passengers', 'sedan'],
  ['SUV', '6 passengers', 'suv'],
  ['Premium Car', '4 passengers', 'premium-car'],
];
export const deliveryVehicles = [
  ['Bike Courier', 'Documents and small parcels', 'bike-courier'],
  ['Small Parcel', 'Compact parcels', 'bike-courier'],
  ['Auto Cargo', 'Medium packages', 'auto-cargo'],
  ['Mini Tempo', 'Commercial goods', 'mini-tempo'],
  ['Pickup Truck', 'Large equipment', 'pickup-truck'],
  ['Large Tempo', 'Bulk deliveries', 'large-tempo'],
  ['Truck', 'Heavy cargo', 'truck'],
];
export function vehicleImage(name) {
  const vehicle = [...rideVehicles, ...deliveryVehicles].find(([label]) => label === name);
  return vehicle ? `/assets/vehicles/${vehicle[2]}.webp` : null;
}
export function locate() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error('Location is unavailable on this device.'));
    navigator.geolocation.getCurrentPosition(({ coords }) => resolve([coords.longitude, coords.latitude]), error => {
      reject(new Error(error.code === 1 ? 'Allow location access in your browser settings and try again.' : 'Your location could not be found. Try again.'));
    }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 20000 });
  });
}
