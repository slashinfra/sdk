import { Slashinfra } from "../../src/index.js";

export interface LiveGrant {
  id: string;
  url: string;
}

export async function createGrant(): Promise<LiveGrant> {
  const si = new Slashinfra();
  const name = `sdk-live-browser-${Date.now().toString(36)}`;
  const vm = await si.svms.create({ name });
  const grant = await vm.grants.create({
    methods: ["GET", "POST", "PUT"],
    paths: ["/bin/bash", "/home/user/**"],
    ttl: 600,
  });
  return { id: vm.id, url: grant.url };
}

export async function deleteSvm(id: string): Promise<void> {
  const si = new Slashinfra();
  await si.svms.delete(id);
}
