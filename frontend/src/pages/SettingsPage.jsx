// src/pages/SettingsPage.jsx
import React from "react";
import { LogOut } from "lucide-react";

import PageHeader from "../components/layout/PageHeader.jsx";
import Card, { CardBody, CardHeader } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import ThemeToggle from "../components/ThemeToggle.jsx";
import LeagueSwitch from "../components/layout/LeagueSwitch.jsx";
import { useAuth } from "../contexts/AuthContext.jsx";
import { useTheme } from "../contexts/ThemeContext.jsx";

function Row({ title, description, control }) {
  return (
    <div className="flex items-center justify-between gap-6 border-t border-line px-5 py-4 first:border-t-0">
      <div className="min-w-0">
        <p className="text-sm font-medium text-content">{title}</p>
        {description ? <p className="mt-0.5 text-sm text-muted">{description}</p> : null}
      </div>
      <div className="shrink-0">{control}</div>
    </div>
  );
}

export default function SettingsPage({ league, setLeague }) {
  const { user, logout } = useAuth();
  const { theme } = useTheme();

  const themeDescription = {
    light: "Always light.",
    dark: "Always dark.",
    system: "Follows your operating system.",
  }[theme];

  return (
    <div className="space-y-4">
      <PageHeader title="Settings" className="mb-2" />
      <Card>
        <CardHeader title="Appearance" />
        <div className="mt-2">
          <Row title="Theme" description={themeDescription} control={<ThemeToggle />} />
        </div>
      </Card>

      <Card>
        <CardHeader title="Preferences" />
        <div className="mt-2">
          <Row
            title="Default league"
            description="Which league loads when you open Field Day."
            control={<LeagueSwitch league={league} setLeague={setLeague} className="w-40" />}
          />
        </div>
      </Card>

      <Card>
        <CardHeader title="Account" />
        <div className="mt-2">
          <Row
            title="Signed in as"
            description={user?.email || "—"}
            control={
              user?.emailVerified ? (
                <span className="text-xs text-positive">Verified</span>
              ) : (
                <span className="text-xs text-subtle">Unverified</span>
              )
            }
          />
          <Row
            title="Sign out"
            description="End your session on this device."
            control={
              <Button variant="secondary" size="sm" onClick={logout}>
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                Sign out
              </Button>
            }
          />
        </div>
      </Card>

      <CardBody className="px-1 py-0">
        <p className="text-xs text-subtle">
          Projections are statistical estimates from historical box scores, not predictions or
          betting advice.
        </p>
      </CardBody>
    </div>
  );
}
