import React from "react";
import { AnimatePresence } from "framer-motion";
import type { ReminderItem, TurnResult } from "../../lib/protocol";
import { LaunchPanel } from "./LaunchPanel";
import { ChronoPanel } from "./ChronoPanel";
import { WebIntelPanel } from "./WebIntelPanel";
import { TelemetryPanel } from "./TelemetryPanel";
import { LoadoutPanel } from "./LoadoutPanel";
import { AnswerPanel } from "./AnswerPanel";

interface PanelRouterProps {
  turn: TurnResult | null;
  onQuickAction: (cmd: string) => void;
}

export const PanelRouter: React.FC<PanelRouterProps> = ({ turn, onQuickAction }) => {
  if (!turn) return null;

  const renderPanel = () => {
    if (turn.ui_card === "launch_card" && Object.keys(turn.card_payload).length > 0) {
      return <LaunchPanel key="launch" payload={turn.card_payload} />;
    }
    if (turn.ui_card === "countdown_card" && turn.card_payload.reminder) {
      return (
        <ChronoPanel
          key="chrono"
          reminder={turn.card_payload.reminder as ReminderItem}
        />
      );
    }
    if (turn.ui_card === "web_intel_card" && Object.keys(turn.card_payload).length > 0) {
      return <WebIntelPanel key="web" payload={turn.card_payload} />;
    }
    if (turn.ui_card === "telemetry_card" && Object.keys(turn.card_payload).length > 0) {
      return <TelemetryPanel key="telem" payload={turn.card_payload} />;
    }
    if (turn.ui_card === "loadout_card" && Object.keys(turn.card_payload).length > 0) {
      return <LoadoutPanel key="loadout" payload={turn.card_payload} />;
    }
    if (
      turn.display_markdown ||
      turn.quick_actions.length > 0 ||
      turn.ui_card === "crimson_security_gate"
    ) {
      return (
        <AnswerPanel
          key="answer"
          markdown={turn.display_markdown}
          quickActions={turn.quick_actions}
          isThreat={turn.ui_card === "crimson_security_gate"}
          onQuickAction={onQuickAction}
        />
      );
    }
    return null;
  };

  return <AnimatePresence mode="wait">{renderPanel()}</AnimatePresence>;
};
