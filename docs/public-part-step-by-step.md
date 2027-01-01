**English** | [Português](public-part-step-by-step.pt-BR.md)

# Use a part from a public CAD, without programming

You copy the part, get a description of it as text, ask for the change in the chat and paste the team's version in Onshape. Everything is done in the browser and does not spend the API quota.

The Onshape buttons are in **bold**. If a name is different on your screen, send a screenshot in the chat.

## Easier way: the page

For flat plates and straight tubes, open the file `pagina/copiar-peca.html` with a double click. It works in the browser, without installing anything, and sends no data. It is in Portuguese. First copy the document (step 1 below). After that, the page guides the rest: it checks the text, draws the part, lets you change the sizes, gives you the code and compares the finished part with the plan.

If the page cannot rebuild the part, it prepares a request for Claude Code. The steps below are for that case.

## 1. Copy the document

1. Open the link of the public CAD and sign in to your account.
2. Look for a tab called `LICENSE`. If there is one, read it before you go on: it can limit the use.
3. Click **Make a copy to edit**. If this button does not appear, open the menu with three lines, in the top left corner, and choose **Copy workspace**.
4. Name the copy and leave it private. To check, open **Share**: "All Onshape users" must not be in the list.
5. Keep the link of the original document and the number of the team.

## 2. Describe the part

1. In your copy, click the **+** in the bottom left corner and choose **Create Feature Studio**.
2. Delete all the text that comes in the new tab.
3. Copy the whole content of the file `docs/fs-cookbook/descrever-peca.fs`, paste it in the tab and click **Commit**. If a red error appears, copy it and send it in the chat.
4. Open the Part Studio tab that has the part.
5. At the end of the toolbar, open the small arrow of the custom features menu. **Descrever peca** ("describe part") appears in **Custom features in this workspace**. Do not use **Add custom features**: that button searches other documents and asks you to create a version.
6. Click the part. Fill in the name, the team and the link. Confirm with ✓.
7. Open the FeatureScript notices panel, at the `{✓}` icon on the right side.
8. Copy from the line `001| PECA` to the line `FIM`. If the text appears more than once, copy only the last one.
9. Paste it in the chat and say what you want to change.

### If the document only has an Assembly

Custom features only work in a Part Studio. Take a copy of the part to one:

1. Open the Assembly tab and choose **Create Part Studio in context**. As the origin, use the origin of the Assembly.
2. In the new Part Studio, open **Transform**, choose **Copy in place** and click the part. Confirm with ✓.
3. Use **Descrever peca** on that copy, from step 5 above. The Feature Studio must be in the same document.

### If something does not appear

The text does not appear on the part or in the feature window, only in the `{✓}` panel of the Part Studio. If the panel is empty, leave it open, double-click the feature and confirm with ✓ again.

The feature does not change the part. If you want, delete it from the list after you copy the text.

If **Descrever peca** does not appear, check three things:

- The Feature Studio and the Part Studio are in the **same document**.
- You clicked **Commit** after you pasted.
- The `{✓}` icon of the Feature Studio is not red. If it is, click it and send the message in the chat.

### What the text does not tell

- Name and material of the part: Onshape does not let a feature read them. Look at the original part and tell them in the chat.
- Tolerances, bearing fit, finish and thread. A threaded hole can look plain.
- Sketches, variables and the reason for each size.
- Loads, strength and what touches the part in the assembly.
- Exact sizes of free curves and surfaces. The text warns when there are any.

## 3. Create the team's version

Before this step, the chat shows the plan of the part and waits for your approval.

1. Create a new document in Onshape, private.
2. Create a Feature Studio, paste the file of the new part and click **Commit**, as in step 2.
3. In the Part Studio of the same document, open the custom features menu, choose the feature of the part and confirm with ✓.
4. Repeat step 2 on the new part and paste the text in the chat, for the check.

## 4. Change a size

1. In the feature list, double-click the feature of the part.
2. Change the number and confirm with ✓.
3. To use a variable of the Variable Studio, insert the Variable Studio in the Part Studio, above the feature of the part. Then type `#` and the name of the variable in the field, for example `#thickness`.
