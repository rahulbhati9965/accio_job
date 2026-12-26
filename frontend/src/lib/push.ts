import { api } from './api';

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export async function isPushSupported(): Promise<boolean> {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
}

export async function subscribeToWicketAlerts(matchId: string): Promise<string> {
  if (!(await isPushSupported())) {
    return 'Push notifications are not supported in this browser.';
  }
  const { enabled, publicKey } = await api.getVapidKey();
  if (!enabled || !publicKey) {
    return 'Wicket push alerts are not configured on the server.';
  }
  const permission = await Notification.requestPermission();
  if (permission !== 'granted') {
    return 'Notification permission was denied.';
  }
  const reg = await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(publicKey) as BufferSource,
    });
  }
  await api.subscribePush(matchId, sub.toJSON());
  return 'Subscribed to wicket alerts!';
}
