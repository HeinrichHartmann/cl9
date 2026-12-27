# Design

- **Which repository**: that of `origin`. Nothing new in the manifest. A folder inside another repository has none of its own.
- **Reading**: one GraphQL query for open issues and one for those closed in the last 90 days. While a browser is connected cl9
  asks every 20 s for the number of issues and the latest change (1 point of 5,000 per hour), and reads the issues when that
  differs, or after 5 minutes: a blocker in another repository changes nothing here.
- **`create(title, text, sender, public)`** returns where the task is. The provider signs it with the sender, since only the
  provider knows whether the place is public. GitHub issues of a public repository are refused without `public`, and never
  name the sender: the names of private projects are not for the public.
- **Todoist and Linear** refuse `create` and name their own tool. No project uses them yet.
- **Not a message**: nothing is typed into the other agent's session. It finds the task when it looks at its list.
