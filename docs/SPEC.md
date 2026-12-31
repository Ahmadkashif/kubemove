# Spec

**User:** a developer or platform engineer who must upgrade Kubernetes and has a folder of old settings files.

## Acceptance criteria

1. For any release from 1.16 to 1.36, it says which objects will be refused and when each version went away.
2. It names the exact fields to rename, move, add or remove, and rewrites them, for every kind with field changes in the official guide that can be settled from the file.
3. It never calls an object fixed when the newer release would refuse it, and it marks guesses and gaps for a person.
4. A rewrite leaves untouched lines, comments and other objects as they were, or says the same thing in a standard layout.
5. The command line shows, rewrites and exports, with exit codes that a build can use, and unreadable files are reported.
6. On projects not used while building, the result is judged by a separate library and compared with two simple fixes.

## Out of scope

Talking to a cluster, Helm templates, custom kinds, permissions, and rules that the published API description does not hold.
