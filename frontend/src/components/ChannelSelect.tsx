import { useMemo } from "react";
import { Hash, Volume2 } from "lucide-react";
import type { DiscordChannelDTO, OptionalSnowflake, Snowflake } from "../types/api";
import { SearchableCombobox, type ComboboxOption } from "./SearchableCombobox";

interface ChannelOption extends ComboboxOption {
  kind: "text" | "voice";
  category: string | null;
}

interface BaseProps {
  textChannels?: DiscordChannelDTO[];
  voiceChannels?: DiscordChannelDTO[];
  mode?: "text" | "voice" | "both";
  placeholder?: string;
  disabled?: boolean;
  label?: string;
  helperText?: string;
}

export interface SingleChannelSelectProps extends BaseProps {
  value: OptionalSnowflake;
  onChange: (value: OptionalSnowflake) => void;
}

export interface MultiChannelSelectProps extends BaseProps {
  values: Snowflake[];
  onChange: (values: Snowflake[]) => void;
}

const EMPTY_CHANNELS: DiscordChannelDTO[] = [];

function useChannelOptions(
  textChannels: DiscordChannelDTO[],
  voiceChannels: DiscordChannelDTO[],
  mode: "text" | "voice" | "both",
): ChannelOption[] {
  return useMemo(() => {
    const items: ChannelOption[] = [];
    if (mode === "text" || mode === "both") {
      for (const ch of textChannels) {
        items.push({
          id: ch.id,
          label: ch.name,
          group: ch.category ?? undefined,
          category: ch.category,
          kind: "text",
        });
      }
    }
    if (mode === "voice" || mode === "both") {
      for (const ch of voiceChannels) {
        items.push({
          id: ch.id,
          label: ch.name,
          group: ch.category ?? undefined,
          category: ch.category,
          kind: "voice",
        });
      }
    }
    // Preserve backend (category.position, channel.position) ordering.
    return items;
  }, [textChannels, voiceChannels, mode]);
}

function ChannelIcon({
  kind,
  className = "h-3.5 w-3.5 shrink-0 text-[#949ba4]",
}: {
  kind: "text" | "voice";
  className?: string;
}) {
  return kind === "voice" ? (
    <Volume2 className={className} />
  ) : (
    <Hash className={className} />
  );
}

export function ChannelSelect({
  textChannels = EMPTY_CHANNELS,
  voiceChannels = EMPTY_CHANNELS,
  mode = "text",
  value,
  onChange,
  placeholder = "請選擇頻道",
  disabled = false,
  label,
  helperText,
}: SingleChannelSelectProps) {
  const options = useChannelOptions(textChannels, voiceChannels, mode);

  return (
    <SearchableCombobox
      mode="single"
      options={options}
      value={value}
      onChange={onChange}
      label={label}
      helperText={helperText}
      placeholder={placeholder}
      searchPlaceholder="搜尋頻道名稱或分類..."
      emptyText="找不到符合條件的頻道"
      disabled={disabled}
      grouped
      defaultGroupLabel="未分類頻道"
      renderSelected={(selected, rawValue) =>
        selected ? (
          <>
            <ChannelIcon
              kind={selected.kind}
              className="h-4 w-4 shrink-0 text-[#949ba4]"
            />
            <span className="min-w-0 truncate text-[#f2f3f5]">{selected.label}</span>
            {selected.category && (
              <span className="hidden min-w-0 truncate text-xs text-[#949ba4] sm:inline">
                （{selected.category}）
              </span>
            )}
          </>
        ) : (
          <span className="truncate font-mono text-xs text-amber-300">
            未知頻道（ID：{rawValue}）
          </span>
        )
      }
      renderOption={(opt) => (
        <>
          <ChannelIcon kind={opt.kind} />
          <span className="truncate">{opt.label}</span>
        </>
      )}
    />
  );
}

export function ChannelMultiSelect({
  textChannels = EMPTY_CHANNELS,
  voiceChannels = EMPTY_CHANNELS,
  mode = "text",
  values,
  onChange,
  placeholder = "選擇頻道...",
  disabled = false,
  label,
  helperText,
}: MultiChannelSelectProps) {
  const options = useChannelOptions(textChannels, voiceChannels, mode);

  return (
    <SearchableCombobox
      mode="multiple"
      options={options}
      values={values}
      onChange={onChange}
      label={label}
      helperText={helperText}
      placeholder={placeholder}
      searchPlaceholder="搜尋頻道名稱或分類..."
      emptyText="找不到符合條件的頻道"
      disabled={disabled}
      grouped
      defaultGroupLabel="未分類頻道"
      removeChipLabel="移除頻道"
      renderChip={(ch, id) => (
        <>
          <ChannelIcon
            kind={ch?.kind ?? "text"}
            className="h-3 w-3 shrink-0 text-[#949ba4]"
          />
          <span className="truncate">{ch ? ch.label : id}</span>
        </>
      )}
      renderOption={(opt) => (
        <>
          <ChannelIcon kind={opt.kind} />
          <span className="truncate">{opt.label}</span>
        </>
      )}
    />
  );
}
