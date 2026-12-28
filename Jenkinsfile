pipeline {
    agent { label 'linux-docker' }
    options {
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
        timestamps()
    }
    parameters {
        booleanParam(name: 'PUBLISH', defaultValue: false, description: 'Publish a verified main build to GHCR')
    }
    stages {
        stage('Test and render') {
            steps { sh 'bash scripts/check.sh' }
        }
        stage('Build, smoke and scan') {
            steps { sh 'bash scripts/image.sh' }
        }
        stage('Exercise GitOps') {
            when { branch 'main' }
            steps { sh 'bash scripts/e2e.sh' }
        }
        stage('Publish verified candidate') {
            when { allOf { branch 'main'; expression { return params.PUBLISH } } }
            steps {
                input message: 'Publish this tested image to GHCR?', submitter: 'release-managers'
                withCredentials([usernamePassword(credentialsId: 'ghcr-publisher',
                    usernameVariable: 'REGISTRY_USER', passwordVariable: 'REGISTRY_TOKEN')]) {
                    sh '''
                        set +x
                        set -eu
                        export DOCKER_CONFIG="$(mktemp -d)"
                        trap 'rm -rf "$DOCKER_CONFIG"' EXIT
                        printf '%s' "$REGISTRY_TOKEN" | docker login ghcr.io -u "$REGISTRY_USER" --password-stdin
                        bash scripts/publish.sh
                    '''
                }
            }
        }
    }
    post {
        always {
            archiveArtifacts artifacts: 'reports/trivy.json,reports/release.ref', allowEmptyArchive: true
            deleteDir()
        }
    }
}
