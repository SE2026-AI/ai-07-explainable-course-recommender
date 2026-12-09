import { Navigate } from "react-router-dom";
import type { ApiClient } from "../api/client";
import { ChatPanel } from "../components/ChatPanel";
import { ErrorBanner } from "../components/ErrorBanner";
import { useAccount } from "../lib/account";
import { useApi } from "../lib/useApi";

export function ChatPage({ client }: { client: ApiClient }) {
  const { session } = useAccount();
  const profile = session?.profile;
  const [catalog, retry] = useApi(profile ? (s) => client.curriculumCourses("HUS", profile.curriculum_code, s) : null,
    [client, profile?.curriculum_code]);
  if (!profile) return <Navigate to="/tai-khoan" replace />;
  return <div className="account-page">
    {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retry} />}
    <ChatPanel key={`${session!.user.user_id}/${profile.curriculum_code}`} courses={catalog.state === "ok" ? catalog.data.courses : []} />
  </div>;
}
