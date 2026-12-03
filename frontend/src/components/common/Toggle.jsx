/** On/off switch (role="switch"). Works in both LTR and RTL because it uses logical margins. */
export default function Toggle({ checked, onChange, label, disabled }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`flex h-6 w-11 shrink-0 items-center rounded-full transition-all duration-300
        focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-2
        disabled:cursor-not-allowed disabled:opacity-60
        ${checked ? "bg-brand-gradient shadow-glow" : "bg-gray-300 hover:bg-gray-400/80"}`}
    >
      <span
        className={`block h-5 w-5 rounded-full bg-white shadow-md transition-[margin,transform] duration-300 ease-out active:scale-90 ${
          checked ? "ms-[1.375rem]" : "ms-0.5"
        }`}
      />
    </button>
  );
}
