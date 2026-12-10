const { GitHub, Manifest } = require('release-please');

const conventionalHeader = /^(?:feat|fix|deps|perf|revert|docs|style|refactor|test|build|ci|chore)(?:\([^)]+\))?!?:[ \t]*/;
const generatedMergeHeader = /^Merge (?:pull request #\d+\b|(?:branch|remote-tracking branch|tag|commit) ['"])/;

function usePatchForFreeformCommits(github) {
  const originalCommits = github.mergeCommitIterator.bind(github);
  github.mergeCommitIterator = async function* (branch, options) {
    for await (const commit of originalCommits(branch, options)) {
      const message = commit.message.trimStart();
      const header = message.split('\n', 1)[0];
      const override = commit.pullRequest?.body?.includes('BEGIN_COMMIT_OVERRIDE');
      if (!header || override || conventionalHeader.test(header) || generatedMergeHeader.test(header)) {
        yield commit;
      } else {
        // Classify the commit for Release Please without changing its Git message or SHA.
        yield { ...commit, message: `fix: ${message}` };
      }
    }
  };
}

async function main() {
  const [owner, repo] = process.env.GITHUB_REPOSITORY.split('/');
  const github = await GitHub.create({
    owner,
    repo,
    token: process.env.GITHUB_TOKEN,
    apiUrl: process.env.GITHUB_API_URL,
    graphqlUrl: process.env.GITHUB_GRAPHQL_URL?.replace(/\/graphql\/?$/, ''),
  });
  usePatchForFreeformCommits(github);

  // Publish merged release PRs before calculating a new proposal from the latest manifest.
  const mergedReleases = await Manifest.fromManifest(github, 'main');
  await mergedReleases.createReleases();
  const nextRelease = await Manifest.fromManifest(github, 'main');
  await nextRelease.createPullRequests();
}

if (require.main === module) {
  main().catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}

module.exports = { usePatchForFreeformCommits };
