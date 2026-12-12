// Lab tabs saved in this browser (LabPage). They are not per user, so logout removes them:
// on a shared lab computer the next person must not open the previous person's canvases.
export const STORAGE_KEY_APP_TABS = 'n2n_app_tabs';
export const STORAGE_KEY_ACTIVE_TAB = 'n2n_active_tab_id';
// Q201: whose tabs these are. Another account (signed in without a logout here) starts empty.
export const STORAGE_KEY_TABS_OWNER = 'n2n_tabs_owner';

export function clearLabStorage(): void {
  try {
    localStorage.removeItem(STORAGE_KEY_APP_TABS);
    localStorage.removeItem(STORAGE_KEY_ACTIVE_TAB);
    localStorage.removeItem(STORAGE_KEY_TABS_OWNER);
  } catch {
    // storage blocked: nothing was saved there either
  }
}

/** Call once the signed-in user is known, before LabPage reads the tabs: keeps them only for their owner. */
export function claimLabStorage(userId: number): void {
  try {
    if (localStorage.getItem(STORAGE_KEY_TABS_OWNER) === String(userId)) return;
    clearLabStorage();
    localStorage.setItem(STORAGE_KEY_TABS_OWNER, String(userId));
  } catch {
    // storage blocked: nothing was saved there either
  }
}
