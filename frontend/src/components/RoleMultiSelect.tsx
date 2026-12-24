import { useMemo } from "react";
import { Shield } from "lucide-react";
import type { DiscordRoleDTO, OptionalSnowflake, Snowflake } from "../types/api";
import { SearchableCombobox, type ComboboxOption } from "./SearchableCombobox";

interface RoleOption extends ComboboxOption {
  color: string;
  managed: boolean;
}

interface RoleMultiSelectProps {
  roles: DiscordRoleDTO[];
  values: Snowflake[];
  onChange: (values: Snowflake[]) => void;
  placeholder?: string;
  disabled?: boolean;
  label?: string;
  helperText?: string;
}

interface RoleSelectProps {
  roles: DiscordRoleDTO[];
  value: OptionalSnowflake;
  onChange: (value: OptionalSnowflake) => void;
  placeholder?: string;
  disabled?: boolean;
  label?: string;
  helperText?: string;
}

function roleDotColor(color: string): string {
  if (!color || color === "#000000") return "#949ba4";
  return color;
}

function useRoleOptions(roles: DiscordRoleDTO[]): RoleOption[] {
  return useMemo(
    () =>
      [...roles]
        .sort((a, b) => b.position - a.position)
        .map((r) => ({
          id: r.id,
          label: r.name,
          color: r.color,
          managed: r.managed,
        })),
    [roles],
  );
}

export function RoleMultiSelect({
  roles,
  values,
  onChange,
  placeholder = "選擇身分組...",
  disabled = false,
  label,
  helperText,
}: RoleMultiSelectProps) {
  const options = useRoleOptions(roles);

  return (
    <SearchableCombobox
      mode="multiple"
      options={options}
      values={values}
      onChange={onChange}
      label={label}
      helperText={helperText}
      placeholder={placeholder}
      searchPlaceholder="搜尋身分組名稱..."
      emptyText="找不到符合條件的身分組"
      disabled={disabled}
      removeChipLabel="移除身分組"
      renderChip={(role, id) => (
        <>
          <span
            className="h-2.5 w-2.5 shrink-0 rounded-full"
            style={{ backgroundColor: roleDotColor(role?.color ?? "#000000") }}
          />
          <span className="truncate">{role ? role.label : id}</span>
        </>
      )}
      renderOption={(role) => (
        <>
          <span
            className="h-2.5 w-2.5 shrink-0 rounded-full"
            style={{ backgroundColor: roleDotColor(role.color) }}
          />
          <span className="truncate">{role.label}</span>
          {role.managed && (
            <span className="rounded bg-[#3f4147] px-1.5 py-0.5 text-[10px] text-[#949ba4]">
              整合管理
            </span>
          )}
        </>
      )}
    />
  );
}

export function RoleSelect({
  roles,
  value,
  onChange,
  placeholder = "請選擇身分組",
  disabled = false,
  label,
  helperText,
}: RoleSelectProps) {
  const options = useRoleOptions(roles);

  return (
    <SearchableCombobox
      mode="single"
      options={options}
      value={value}
      onChange={onChange}
      label={label}
      helperText={helperText}
      placeholder={placeholder}
      searchPlaceholder="搜尋身分組名稱..."
      emptyText="找不到符合條件的身分組"
      disabled={disabled}
      renderSelected={(selected, rawValue) =>
        selected ? (
          <>
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-full"
              style={{ backgroundColor: roleDotColor(selected.color) }}
            />
            <span className="truncate text-[#f2f3f5]">{selected.label}</span>
          </>
        ) : (
          <>
            <Shield className="h-4 w-4 shrink-0 text-amber-300" />
            <span className="truncate font-mono text-xs text-amber-300">
              未知身分組（ID：{rawValue}）
            </span>
          </>
        )
      }
      renderOption={(role) => (
        <>
          <span
            className="h-2.5 w-2.5 shrink-0 rounded-full"
            style={{ backgroundColor: roleDotColor(role.color) }}
          />
          <span className="truncate">{role.label}</span>
        </>
      )}
    />
  );
}
