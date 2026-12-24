import { createContext, useContext } from "react";

export interface FormValidationContextValue {
  setFieldError: (fieldId: string, errorMessage: string | null) => void;
}

export const FormValidationContext =
  createContext<FormValidationContextValue | null>(null);

export function useFormValidation(): FormValidationContextValue | null {
  return useContext(FormValidationContext);
}
