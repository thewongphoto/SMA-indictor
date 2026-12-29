// Eligibility is separate from the saved switches. Never promise banner delivery.
export const signalTypes = [
  ["alert_buy", "phone_buy", "Buy signal"],
  ["alert_monitor", "phone_monitor", "Impending buy signal (End of trading)"],
  ["alert_start", "phone_monitor_start", "Impending buy signal (Start of trading)"],
];

export function alertStatus(line, { settings = {}, storage, push = {} }, device) {
  if (!line.push_enabled) return "Line alerts off";
  if (!signalTypes.some(([field]) => line[field])) return "Choose a signal in Alerts";
  if (!signalTypes.some(([field, master]) => line[field] && settings[master]))
    return "Enable a signal in Settings";
  if (storage !== "local") return "Push unavailable on this server";
  if (!device) return "Checking alert setup…";
  if (!device.installed) return "Add to Home Screen";
  if (!device.supported) return "Web Push unavailable";
  if (device.permission === "denied") return "Allow notifications in phone settings";
  if (device.server === false) return "Finish server setup in Alerts";
  if (push.pending || push.disable_pending) return "Sync pending · Check Alerts";
  if (device.permission !== "granted" || !push.enabled) return "Enable notifications in Alerts";
  if (!push.last_synced || device.server !== true) return "Check sync in Alerts";
  return "Alerts ready";
}

export function phoneState() {
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  return {
    installed: !ios || matchMedia("(display-mode: standalone)").matches || Boolean(navigator.standalone),
    supported: "serviceWorker" in navigator && "PushManager" in window && "Notification" in window,
    permission: window.Notification?.permission,
  };
}
