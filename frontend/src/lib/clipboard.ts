/** Copy text in regular browsers and embedded WebViews that deny Clipboard API writes. */
export async function writeClipboardText(text: string): Promise<void> {
  const value = String(text ?? "");
  if (!value) throw new Error("Nothing to copy.");

  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value);
      return;
    }
  } catch {
    // Fall through to the selection-based path for WebViews without clipboard permission.
  }

  const field = document.createElement("textarea");
  field.value = value;
  field.readOnly = true;
  field.tabIndex = -1;
  field.setAttribute("aria-hidden", "true");
  field.style.position = "fixed";
  field.style.top = "0";
  field.style.left = "-10000px";
  field.style.opacity = "0";
  document.body.appendChild(field);

  try {
    field.focus({ preventScroll: true });
    field.select();
    field.setSelectionRange(0, field.value.length);
    if (!document.execCommand("copy")) {
      throw new Error("Clipboard access was denied.");
    }
  } finally {
    field.remove();
  }
}
