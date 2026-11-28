# Department Agent 0.4.0

Date: 2026-11-28

The department assistant now accepts an outpatient note as a text file or image. Local recognition proposes the visit date, location, chief complaint, medical and family history, medications, other symptoms, and tongue and pulse findings. Review the fields and confirm the patient before filing the visit in the follow-up registry. The record links back to the original file. [Outpatient intake](Outpatient-Record-Intake.md)

In full-text mode, department questions search the connected library first. Sjögren answers can link directly to the relevant guideline section or local reader. Eligible public questions can use Kimi when the library has no supported answer. Administrators can bind provider credentials from the workbench. [Knowledge and retrieval](Knowledge-Optimization.md) · [Model configuration](Model-Configuration.md)

The clinical review and export workflows check source integrity. MingYiRx explains which adjacent visits are comparable and why a pair was excluded. The public installation continues to use synthetic demonstration data. [Review and reliability](Workbench-Reliability-Tech-Spec.md) · [Prescription analysis](../prescription/README.md)
