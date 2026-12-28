// One WebGL renderer for the whole session, shared by every 3D page.
// Creating and destroying contexts on each visit makes Chrome block WebGL for the site.
export const SHARED = {};
