"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState, GlassPanel, PageHeader, SearchInput, StatusIndicator } from "@/components/ui";

const STEPS: { title: string; text: string; href: string; link: string }[] = [
  { title: "Upload", text: "Add a CSV or Parquet file. It is read, hashed and stored as version 1. Every later upload becomes the next version, and nothing is overwritten.", href: "/datasets/new", link: "Upload a dataset" },
  { title: "Look at the profile", text: "See what each column holds, which values look like placeholders, how columns go together and whether one gives the label away.", href: "/profiling", link: "Open profiling" },
  { title: "Write down what is valid", text: "Draft a contract from a version you trust and review its limits. The draft knows what the data looks like, not what is correct.", href: "/contracts", link: "Open contracts" },
  { title: "Compare", text: "Set a baseline version. New versions are compared with it: single columns, missing values, the schema and the relations between columns.", href: "/drift", link: "Open drift analysis" },
  { title: "Decide", text: "The policy turns the evidence into pass, warning or block. The same data, contract and policy always give the same decision.", href: "/policies", link: "Open policies" },
  { title: "Repair and repeat", text: "Run the repair script on your own copy, upload the result as the next version and follow the trend in its history.", href: "/datasets", link: "Open datasets" },
];

const DECISIONS = [
  { status: "PASS", text: "Every release condition of the policy is met. Use the data." },
  { status: "WARNING", text: "Nothing blocks the release, but something deserves a look first. Read the warnings and decide." },
  { status: "BLOCK", text: "At least one blocking condition is violated. Do not train or release until it is solved." },
];

const QUESTIONS: { q: string; a: string }[] = [
  { q: "A column drifted. Is my data bad?", a: "Not by itself. Drift says that the values changed, not that they are wrong. Find out why. If the change is real, test the model on recent data. If it is an error, repair it at the source and add a rule." },
  { q: "The gate warns although the score is high.", a: "The score is an average and can hide a single serious problem. The gate looks at each finding on its own. Read the warnings, not only the number." },
  { q: "Why is a dimension shown as “No evidence”?", a: "Because nothing measured it. Statistical stability needs a reference, for example. It is left out of the score instead of being counted as perfect." },
  { q: "A rule fails that should not.", a: "Contracts drafted from data are guesses. Open the contract, change the limit and save. The old version stays with the old decisions." },
  { q: "I uploaded the file with the wrong delimiter.", a: "Upload the same file again and choose the right one. It becomes a new version." },
  { q: "Does DataSentinel change my data?", a: "No. Stored versions never change. The repair script is text that you read and run yourself." },
  { q: "How do I remove personal data?", a: "An owner can erase a dataset on its page. That deletes its files, versions, profiles and analyses for good and leaves one line in the audit log." },
];

const TERMS: { term: string; text: string }[] = [
  { term: "Adjusted p-value", text: "The chance of seeing such a difference when nothing changed, corrected for the number of columns tested. Small means detectable, not important." },
  { term: "Baseline", text: "The version that new versions are compared with, usually the one a model was trained on." },
  { term: "Broken relation", text: "Two columns no longer go together as before, for example after a wrong join, although each column looks the same on its own." },
  { term: "Contract", text: "A list of rules that say what valid data looks like: types, ranges, allowed values, keys and conditions." },
  { term: "Correlation", text: "How strongly two columns go together, from −1 over 0 (no relation) to +1. DataSentinel uses ranks, so curved relations count as well." },
  { term: "Coverage", text: "Share of the score's weight that had evidence behind it. A score of 95 from 60% of the weight says less than one from 100%." },
  { term: "Decision hash", text: "A fingerprint of the evidence, policy and outcome. Equal hashes mean that nothing relevant differed." },
  { term: "Drift", text: "A change in a column's values that is both detectable and large enough to matter. Either one alone is not reported as drift." },
  { term: "False discovery rate", text: "Share of reported changes that are expected to be chance findings. 1% by default." },
  { term: "Isolation score", text: "How easily a row can be separated from the others by random cuts. 0.5 is ordinary, 1 is isolated." },
  { term: "Label leakage", text: "A column that already contains the answer, often because it is filled in after the outcome. Models trained on it fail in production." },
  { term: "Label shift", text: "The mix of classes changed. For rare classes, a change by a factor of 1.5 counts even when few rows moved." },
  { term: "Placeholder", text: "A value such as -999, “?” or 1900-01-01 that stands for “missing” but is stored as data. It distorts means and models." },
  { term: "PSI", text: "Population stability index. Compares the share of values in ten ranges. By custom, 0.10 is worth a look and 0.25 is a clear change." },
  { term: "Rows moved", text: "The smallest share of rows that would have to change category to turn one mix into the other." },
  { term: "Shift in σ", text: "Average distance the values moved, in standard deviations of the reference. Comparable between columns with different units." },
  { term: "Severity", text: "How serious a failed rule is. The policy decides what each severity does." },
];

export default function GuidePage() {
  const [search, setSearch] = useState("");
  const wanted = search.trim().toLowerCase();
  const terms = TERMS.filter((t) => `${t.term} ${t.text}`.toLowerCase().includes(wanted));
  return (
    <>
      <PageHeader title="Guide" description="How to get from a file to a decision, and what the words and numbers on the way mean." />
      <div className="space-y-5">
        <GlassPanel title="From a file to a decision">
          <ol className="grid grid-cols-1 gap-x-8 gap-y-6 md:grid-cols-2 xl:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="grid grid-cols-[34px_1fr] gap-x-3">
                <span aria-hidden className="tabular grid size-[30px] place-items-center rounded-full border border-gold/50 font-semibold text-gold">{i + 1}</span>
                <div>
                  <h3 className="font-semibold">{s.title}</h3>
                  <p className="mt-1 text-soft">{s.text}</p>
                  <Link href={s.href} className="mt-1.5 inline-block text-gold underline decoration-gold/40 hover:decoration-gold">{s.link}</Link>
                </div>
              </li>
            ))}
          </ol>
        </GlassPanel>
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
          <div className="space-y-5">
            <GlassPanel title="The three decisions">
              <ul className="space-y-4">{DECISIONS.map((d) => <li key={d.status} className="grid grid-cols-[104px_1fr] items-start gap-3"><span><StatusIndicator status={d.status} /></span><span className="text-soft">{d.text}</span></li>)}</ul>
            </GlassPanel>
            <GlassPanel title="Questions">
              <div className="space-y-2.5">
                {QUESTIONS.map((x, i) => (
                  <details key={x.q} open={i === 0} className="group rounded-2xl border border-holo/18 bg-midnight/40 px-4 py-3">
                    <summary className="flex list-none items-start justify-between gap-3 font-medium">{x.q}<span aria-hidden className="text-soft transition-transform group-open:rotate-90">›</span></summary>
                    <p className="pt-2.5 text-soft">{x.a}</p>
                  </details>
                ))}
              </div>
            </GlassPanel>
          </div>
          <GlassPanel title="Words and numbers" className="self-start">
            <SearchInput label="Find a term" value={search} onChange={setSearch} className="mb-4" />
            {terms.length ? <dl className="divide-y divide-holo/12">{terms.map((t) => <div key={t.term} className="grid grid-cols-1 gap-x-5 gap-y-0.5 py-2.5 sm:grid-cols-[170px_1fr]"><dt className="font-medium text-gold">{t.term}</dt><dd className="text-soft">{t.text}</dd></div>)}</dl> : <EmptyState title="No such term">Try a shorter word.</EmptyState>}
          </GlassPanel>
        </div>
      </div>
    </>
  );
}
