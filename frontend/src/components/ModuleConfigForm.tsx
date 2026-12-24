import { NoConfigModuleForm } from "./module-forms/AdminForms";
import type { ModuleConfigFormProps } from "./module-forms/helpers";
import { MODULE_FORM_REGISTRY } from "./module-forms/registry";

export function ModuleConfigForm(props: ModuleConfigFormProps) {
  const FormComponent =
    MODULE_FORM_REGISTRY[props.moduleKey] ?? NoConfigModuleForm;
  return <FormComponent {...props} />;
}
