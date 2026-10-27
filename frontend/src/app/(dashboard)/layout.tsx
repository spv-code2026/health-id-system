"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Shield, LayoutDashboard, ListChecks, SearchCheck,
  FileText, Settings, LogOut, PlayCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", label: "Панель", icon: LayoutDashboard },
  { href: "/verify", label: "Проверка", icon: PlayCircle },
  { href: "/sessions", label: "Сессии", icon: ListChecks },
  { href: "/review", label: "Очередь проверки", icon: SearchCheck },
  { href: "/governance", label: "Документация", icon: FileText },
  { href: "/settings", label: "Настройки", icon: Settings },
];

const ROLE_RU: Record<string, string> = {
  admin: "Администратор",
  identity_reviewer: "Проверяющий",
  auditor: "Аудитор",
  intake: "Оператор",
  researcher: "Исследователь",
};

function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const [role, setRole] = useState<string>("");

  useEffect(() => {
    const token = localStorage.getItem("ukz17_token");
    if (!token) {
      router.replace("/login");
      return;
    }
    setRole(localStorage.getItem("ukz17_role") || "");
  }, [router]);

  function logout() {
    localStorage.removeItem("ukz17_token");
    localStorage.removeItem("ukz17_role");
    router.replace("/login");
  }

  return (
    <aside className="w-64 border-r border-slate-800 bg-slate-950/60 flex flex-col shrink-0">
      <div className="p-6 border-b border-slate-800">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-blue-500/10 border border-blue-500/20 flex items-center justify-center">
            <Shield className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <div className="font-semibold text-sm text-white">УКЗ-17</div>
            <div className="text-xs text-slate-400">Верификация личности</div>
          </div>
        </div>
      </div>

      <nav className="flex-1 p-3 space-y-1">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active =
            pathname === href || pathname.startsWith(href + "/");
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition",
                active
                  ? "bg-blue-500/10 text-blue-400 border border-blue-500/20"
                  : "text-slate-400 hover:text-white hover:bg-slate-800/50"
              )}
            >
              <Icon className="w-4 h-4" />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="p-3 border-t border-slate-800">
        <div className="px-3 py-2 text-xs text-slate-500">
          Роль:{" "}
          <span className="text-blue-400 font-medium">
            {ROLE_RU[role] || role || "—"}
          </span>
        </div>
        <button
          onClick={logout}
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition"
        >
          <LogOut className="w-4 h-4" />
          Выйти
        </button>
      </div>
    </aside>
  );
}

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-screen flex bg-[#0a0e1a]">
      <Suspense
        fallback={<div className="w-64 border-r border-slate-800 bg-slate-950/60" />}
      >
        <Sidebar />
      </Suspense>
      <main className="flex-1 overflow-auto">{children}</main>
    </div>
  );
}
