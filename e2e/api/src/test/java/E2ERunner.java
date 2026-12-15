import com.intuit.karate.junit5.Karate;

class E2ERunner {

    @Karate.Test
    Karate testAll() {
        return Karate.run("classpath:health", "classpath:documents", "classpath:sample",
                        "classpath:analyses", "classpath:chat", "classpath:workflows")
                .relativeTo(getClass());
    }

    @Karate.Test
    Karate testSmoke() {
        return Karate.run("classpath:health")
                .tags("@smoke")
                .relativeTo(getClass());
    }
}
