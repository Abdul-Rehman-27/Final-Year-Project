// Shared by the emergency notice and the medical card banner (plan phase 8). The emergency number is a constant of the app; the hospital number comes from the portal contact.
export const EMERGENCY_NUMBER = "1122";

const CALL = {
  english: (hospital, number) => `In an emergency call ${hospital ? `the hospital on ${hospital} or ` : ""}${number}.`,
  urdu: (hospital, number) => `ایمرجنسی میں ${hospital ? `ہسپتال ${hospital} یا ` : ""}${number} پر کال کریں۔`,
  roman: (hospital, number) => `Emergency mein ${hospital ? `hospital ${hospital} ya ` : ""}${number} par call karein.`,
};

export const callLine = (language, hospital = "") => (CALL[language] || CALL.english)(hospital, EMERGENCY_NUMBER);
