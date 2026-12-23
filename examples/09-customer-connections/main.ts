// One project for each customer: their agents get the customer's API key by label, and no VM holds the key.
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const customer = "customer-acme";
if (!(await si.projects.list()).some((project) => project.name === customer)) {
  await si.projects.create({ name: customer });
}
const acme = si.project(customer);
for (const name of ["support", "research"]) {
  await acme.svms.getOrCreate({ name, labels: { role: "agent" } });
}
const billing = await acme.connections.create({
  provider: "api_key",
  name: "billing",
  hosts: ["api.example.com"],
  key: process.env.CUSTOMER_API_KEY ?? "",
  send_as: { header: "x-api-key" },
});
const { attached, failed } = await acme.connections.attach("billing", { labels: { role: "agent" } });
console.log(
  "attached",
  attached.map((svm) => svm.name),
);
for (const failure of failed) console.log("not attached", failure.name, failure.code);
const { detached } = await acme.connections.detach("billing", { labels: { role: "agent" } });
console.log(
  "detached",
  detached.map((svm) => svm.name),
);
await acme.connections.delete(billing.id);
