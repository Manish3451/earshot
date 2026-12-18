// Leaving a live call: one place that knows whether a call is running, so the tabs and the Back button can ask first.
//   tab click / Back button ─► leaveOk() ─┬─ no call running ─► go
//                                         └─ call running ─► "End the call?" ─► OK: go (the call hangs up)
export const callGuard = { live: false };

export function leaveOk(): boolean {
  return !callGuard.live || confirm("End the call and leave this screen?");
}

// Clicking the tab you are already on ("Live call" while on the call screen) means "take me back to the start".
export const HOME_EVENT = "earshot:home";
