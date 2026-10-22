// src/pages/ProfilePage.jsx - /u/:username. Someone's record and slips, if they let you see them.
import React from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, Lock, UserRound } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import Stats from "../components/social/Stats.jsx";
import UserAvatar from "../components/social/UserAvatar.jsx";
import CopyLineup from "../components/social/CopyLineup.jsx";
import { SlipItem } from "../components/history/SlipViews.jsx";
import { useFollow, useUserProfile, useUserSlips } from "../hooks/useSocial.js";
import { COPY } from "../copy/index.js";

const VIS = { public: "Public", followers: "Followers only", private: "Private" };

export default function ProfilePage() {
  const { username } = useParams();
  const profile = useUserProfile(username);
  const p = profile.data;
  const slips = useUserSlips(username, p?.can_view && !p?.is_you);
  const follow = useFollow(username);

  if (profile.isLoading) return <div className="skeleton h-40 rounded-card" />;
  if (profile.isError || !p) {
    return (
      <Card>
        <EmptyState icon={AlertCircle} tone="negative" title="No one by that name" description={profile.error?.message}
                    action={<Link to="/community" className="text-sm font-semibold text-accent-text">Back to Community</Link>} />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <UserAvatar username={p.username} url={p.avatar_url} size="xl" />
        <div className="min-w-0 flex-1">
      <PageHeader className="mb-0"
        overline={VIS[p.visibility]}
        title={`@${p.username}`}
        subtitle={`${p.followers} followers · ${p.following} following${p.follows_you ? " · follows you" : ""}`}
        actions={p.is_you ? (
          <Link to="/settings" className="text-sm font-semibold text-accent-text">Edit profile</Link>
        ) : (
          <Button size="sm" variant={p.is_following ? "secondary" : "primary"} loading={follow.isPending}
                  onClick={() => follow.mutate(!p.is_following)}>
            {p.is_following ? "Following" : "Follow"}
          </Button>
        )}
      />
        </div>
      </div>

      {p.can_view ? (
        <>
          <Stats stats={p.stats} />
          {/* 23h: your own picks live in My Picks; a second copy here only
              duplicated it. Other people's profiles keep their recent slips. */}
          {p.is_you ? (
            <Link to="/my-picks" className="inline-flex text-sm font-semibold text-accent-text hover:underline">
              {COPY.picks.viewMine}
            </Link>
          ) : <Card className="overflow-hidden">
            {slips.isLoading ? (
              <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <div key={i} className="skeleton h-14" />)}</div>
            ) : slips.data?.length ? (
              <ul>
                {slips.data.map((s) => (
                  <SlipItem key={s.slip_id ?? `b${s.bets[0].id}`} slip={s} readOnly
                            actions={!p.is_you && s.result === "PENDING" ? <CopyLineup slip={s} /> : null} />
                ))}
              </ul>
            ) : (
              <EmptyState icon={UserRound} title="No picks yet" description="Nothing saved so far." />
            )}
          </Card>}
        </>
      ) : (
        <Card>
          <EmptyState icon={Lock} title={p.visibility === "followers" ? "Followers only" : "This profile is private"}
                      description={p.visibility === "followers" ? "Follow to see their picks." : "Their picks aren't shared."} />
        </Card>
      )}
    </div>
  );
}
