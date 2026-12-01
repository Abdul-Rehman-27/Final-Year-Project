// Small inline icons (no extra package). All are decorative: the buttons that use them have their own labels.
const base = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
export const PlusIcon = (props) => <svg {...base} {...props}><path d="M12 5v14M5 12h14" /></svg>;
export const SendIcon = (props) => <svg {...base} {...props}><path d="M12 19V5M5 12l7-7 7 7" /></svg>;
export const StopIcon = (props) => <svg {...base} {...props}><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" /></svg>;
export const DotsIcon = (props) => <svg {...base} {...props}><circle cx="5" cy="12" r="1.2" fill="currentColor" /><circle cx="12" cy="12" r="1.2" fill="currentColor" /><circle cx="19" cy="12" r="1.2" fill="currentColor" /></svg>;
export const PencilIcon = (props) => <svg {...base} {...props}><path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" /></svg>;
export const TrashIcon = (props) => <svg {...base} {...props}><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6" /></svg>;
export const MenuIcon = (props) => <svg {...base} {...props}><path d="M4 6h16M4 12h16M4 18h16" /></svg>;
export const CloseIcon = (props) => <svg {...base} {...props}><path d="M6 6l12 12M18 6L6 18" /></svg>;
export const PrinterIcon = (props) => <svg {...base} {...props}><path d="M6 9V3h12v6M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v7H6z" /></svg>;
export const CheckIcon = (props) => <svg {...base} {...props}><path d="M5 12l5 5L20 7" /></svg>;
export const PanelIcon = (props) => <svg {...base} {...props}><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></svg>;
