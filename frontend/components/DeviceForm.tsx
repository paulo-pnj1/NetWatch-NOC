"use client";

import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { DEVICE_TYPES, type Device, type DeviceType } from "@/lib/types";
import { Button, ErrorNote, Modal, inputClass, labelClass, typeLabel } from "./ui";

const CHECKS = [
  { id: "snmp", label: "SNMP (interfaces, uptime)", note: "needs SNMP_COMMUNITY" },
  { id: "ssh", label: "SSH (Linux CPU, RAM, disk)", note: "needs SSH key and known_hosts" },
  { id: "docker", label: "Docker API", note: "needs docker_url" },
  { id: "zabbix", label: "Zabbix (Windows)", note: "needs ZABBIX_URL and ZABBIX_TOKEN" },
];

export function DeviceForm({ device, onClose, onSaved }: { device?: Device; onClose: () => void; onSaved: () => void }) {
  const editing = device !== undefined;
  const [source, setSource] = useState<"real" | "simulated">(device?.data_source ?? "real");
  const [checks, setChecks] = useState<string[]>(device?.checks ?? []);
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const cfg = device?.check_config ?? {};

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim();
    const config: Record<string, string | number> = {};
    for (const key of ["ssh_username", "docker_url", "zabbix_disk_key"]) if (text(key)) config[key] = text(key);
    for (const key of ["ssh_port", "snmp_port"]) if (text(key)) config[key] = Number(text(key));
    const common = {
      name: text("name"), ip_address: text("ip_address"), device_type: text("device_type") as DeviceType,
      operating_system: text("operating_system") || null, location: text("location") || null,
    };
    setBusy(true);
    setError(undefined);
    try {
      if (editing) {
        await api(`/devices/${device.id}`, { method: "PATCH", body: source === "real" ? { ...common, checks, check_config: config } : common });
      } else {
        await api("/devices", { method: "POST", body: { ...common, data_source: source, ...(source === "real" ? { checks, check_config: config } : {}) } });
      }
      onSaved();
      onClose();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save the device");
      setBusy(false);
    }
  }

  return (
    <Modal title={editing ? `Edit ${device.name}` : "Register device"} onClose={onClose} wide>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2"><ErrorNote message={error} /></div>
        <div><label className={labelClass} htmlFor="name">Name</label><input id="name" name="name" defaultValue={device?.name} className={inputClass} required maxLength={100} /></div>
        <div><label className={labelClass} htmlFor="ip_address">IP address</label><input id="ip_address" name="ip_address" defaultValue={device?.ip_address} className={`${inputClass} font-mono`} required /></div>
        <div>
          <label className={labelClass} htmlFor="device_type">Device type</label>
          <select id="device_type" name="device_type" defaultValue={device?.device_type ?? "linux_server"} className={inputClass}>
            {DEVICE_TYPES.map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}
          </select>
        </div>
        <div><label className={labelClass} htmlFor="operating_system">Operating system</label><input id="operating_system" name="operating_system" defaultValue={device?.operating_system ?? ""} className={inputClass} /></div>
        <div><label className={labelClass} htmlFor="location">Location</label><input id="location" name="location" defaultValue={device?.location ?? ""} className={inputClass} /></div>
        <fieldset className="text-xs">
          <legend className={labelClass}>Data source {editing && "(cannot be changed)"}</legend>
          {(["real", "simulated"] as const).map((v) => (
            <label key={v} className="mr-4 inline-flex items-center gap-1.5">
              <input type="radio" name="source" checked={source === v} disabled={editing} onChange={() => setSource(v)} /> {v}
            </label>
          ))}
        </fieldset>

        {source === "real" ? (
          <div className="space-y-3 sm:col-span-2">
            <p className="text-xs text-slate-500">ICMP (latency and packet loss) is always checked. Optional checks:</p>
            {CHECKS.map((c) => (
              <label key={c.id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={checks.includes(c.id)}
                  onChange={(e) => setChecks((cur) => (e.target.checked ? [...cur, c.id] : cur.filter((x) => x !== c.id)))} />
                {c.label} <span className="text-xs text-slate-500">({c.note})</span>
              </label>
            ))}
            <div className="grid gap-3 sm:grid-cols-3">
              <div><label className={labelClass} htmlFor="ssh_username">SSH user</label><input id="ssh_username" name="ssh_username" defaultValue={String(cfg.ssh_username ?? "")} placeholder="netwatch" className={inputClass} /></div>
              <div><label className={labelClass} htmlFor="ssh_port">SSH port</label><input id="ssh_port" name="ssh_port" type="number" defaultValue={cfg.ssh_port as number | undefined} placeholder="22" className={inputClass} /></div>
              <div><label className={labelClass} htmlFor="snmp_port">SNMP port</label><input id="snmp_port" name="snmp_port" type="number" defaultValue={cfg.snmp_port as number | undefined} placeholder="161" className={inputClass} /></div>
              <div className="sm:col-span-2"><label className={labelClass} htmlFor="docker_url">Docker API URL</label><input id="docker_url" name="docker_url" defaultValue={String(cfg.docker_url ?? "")} placeholder="http://socket-proxy:2375" className={inputClass} /></div>
              <div><label className={labelClass} htmlFor="zabbix_disk_key">Zabbix disk key</label><input id="zabbix_disk_key" name="zabbix_disk_key" defaultValue={String(cfg.zabbix_disk_key ?? "")} placeholder="vfs.fs.size[C:,pused]" className={inputClass} /></div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-violet-300 sm:col-span-2">Simulated devices get generated measurements and are always labelled SIMULATED.</p>
        )}
        <div className="flex justify-end gap-2 sm:col-span-2">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</Button>
        </div>
      </form>
    </Modal>
  );
}
