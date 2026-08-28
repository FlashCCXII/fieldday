// src/utils/cn.js
// Minimal class-name joiner. Kept dependency-free on purpose - the app doesn't
// have enough conditional-class complexity to justify clsx + tailwind-merge.
export function cn(...classes) {
  return classes.filter(Boolean).join(" ");
}

export default cn;
