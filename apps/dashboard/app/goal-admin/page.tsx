import { GoalAdminScreen } from "@/components/screens/goal-admin-screen";
import { AdministratorAccess } from "@/components/administrator-access";

export default function GoalAdminPage() {
  return <AdministratorAccess><GoalAdminScreen /></AdministratorAccess>;
}
